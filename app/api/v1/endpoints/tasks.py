from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse, Response
import requests
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.deps.auth import get_current_user
from app.core.security import decode_token
from app.models.user import User
from app.schemas.task import TaskOut
import app.services.input_parser_service as input_parser_service
import app.services.task_emulation_service as task_emulation_service
import app.services.task_service as task_service
from app.services.task_socketio_service import publish_tasks_snapshot_sync
from app.services.object_storage import ObjectStorageService, guess_content_type
from app.services import system_state_service

router = APIRouter(prefix="/tasks", tags=["tasks"])
HTTP_FALLBACK_TIMEOUT_SECONDS = 15


def _source_name_candidates(value: str) -> list[str]:
    decoded = unquote(value)
    encoded = quote(decoded)
    variants = [value, decoded, encoded, quote(value)]
    result: list[str] = []
    for item in variants:
        if item and item not in result:
            result.append(item)
    return result


def _source_response_filename(value: str) -> str:
    return unquote(value).split("/")[-1]


def _dedupe_strs(items: list[str | None]) -> list[str]:
    out: list[str] = []
    for item in items:
        if item and item not in out:
            out.append(item)
    return out


def _content_disposition(filename: str, *, inline: bool = False) -> str:
    mode = "inline" if inline else "attachment"
    ascii_name = filename.encode("ascii", errors="ignore").decode("ascii") or "file"
    utf8_name = quote(filename, safe="")
    return f"{mode}; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_name}"


@router.get("", response_model=list[TaskOut], summary="List tasks")
def get_tasks(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[TaskOut]:
    tasks = task_service.list_tasks(db)
    return [task_service.to_task_out(task) for task in tasks]


@router.get("/api-balance", summary="Get latest API balance")
def get_api_balance(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    return {"balance": system_state_service.get_api_balance(db)}


@router.get("/{task_id}", response_model=TaskOut, summary="Get task by id")
def get_task(
    task_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> TaskOut:
    task = task_service.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task_service.to_task_out(task)


@router.get("/{task_id}/result-file", summary="Get task result file (proxy-safe)")
def get_task_result_file(
    task_id: str,
    db: Session = Depends(get_db),
):
    task = task_service.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    if not task.report_name:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Result file is missing")

    storage = ObjectStorageService()
    if storage.is_configured():
        key = f"tasks/{task.id}/result/{task.report_name}"
        try:
            content, content_type = storage.download_bytes(key)
            return Response(
                content=content,
                media_type=content_type or guess_content_type(Path(task.report_name)) or "application/octet-stream",
                headers={"Content-Disposition": f'attachment; filename="{task.report_name}"'},
            )
        except Exception:
            pass

    local_path = Path("storage/tasks") / task.id / "result" / task.report_name
    if not local_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Result file is missing")
    media_type = guess_content_type(local_path) or "application/octet-stream"
    return FileResponse(path=local_path, media_type=media_type, filename=task.report_name)


@router.get("/{task_id}/sources/{source_name:path}", summary="Get task source file (proxy-safe)")
def get_task_source_file(
    task_id: str,
    source_name: str,
    db: Session = Depends(get_db),
):
    task = task_service.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    source_name_decoded = unquote(source_name)
    disposition_name = _source_response_filename(source_name_decoded)
    storage = ObjectStorageService()

    for local_part in _dedupe_strs([source_name, disposition_name]):
        local_path = Path("storage/tasks") / task.id / "sources" / local_part
        if local_path.exists():
            media_type = guess_content_type(local_path) or "application/octet-stream"
            return FileResponse(path=local_path, media_type=media_type, filename=disposition_name)

    match_pool = set(_source_name_candidates(source_name))
    matched_entries = [
        item
        for item in (task.source_files or [])
        if bool(set(_source_name_candidates(item.file_name)).intersection(match_pool))
    ]

    key_candidates: list[str | None] = []
    for entry in matched_entries:
        key_candidates.append(entry.object_key)
    for entry in matched_entries:
        key_candidates.append(f"tasks/{task.id}/sources/{entry.file_name}")
    key_candidates.append(f"tasks/{task.id}/sources/{disposition_name}")
    for variant in _source_name_candidates(source_name_decoded):
        key_candidates.append(f"tasks/{task.id}/sources/{variant}")
    for entry in matched_entries:
        key_candidates.append(storage.key_from_public_url(entry.file_url))

    if task.source_file_url:
        legacy_names = set(_source_name_candidates(task.source_file_name or ""))
        if not legacy_names or match_pool.intersection(legacy_names):
            key_candidates.append(storage.key_from_public_url(task.source_file_url))

    if storage.is_configured():
        for key in _dedupe_strs(key_candidates):
            try:
                content, content_type = storage.download_bytes(key)
                return Response(
                    content=content,
                    media_type=content_type or guess_content_type(Path(disposition_name)) or "application/octet-stream",
                    headers={"Content-Disposition": _content_disposition(disposition_name)},
                )
            except Exception:
                continue

        try:
            client = storage._get_client()  # noqa: SLF001
            continuation_token: str | None = None
            while True:
                kwargs = {"Bucket": storage.bucket, "Prefix": f"tasks/{task_id}/sources/"}
                if continuation_token:
                    kwargs["ContinuationToken"] = continuation_token
                response = client.list_objects_v2(**kwargs)
                for item in response.get("Contents", []):
                    obj_key = item.get("Key")
                    if not obj_key:
                        continue
                    basename = unquote(obj_key.rsplit("/", 1)[-1])
                    if basename != disposition_name:
                        continue
                    content, content_type = storage.download_bytes(obj_key)
                    return Response(
                        content=content,
                        media_type=content_type or guess_content_type(Path(disposition_name)) or "application/octet-stream",
                        headers={"Content-Disposition": _content_disposition(disposition_name)},
                    )
                if not response.get("IsTruncated"):
                    break
                continuation_token = response.get("NextContinuationToken")
        except Exception:
            pass

    http_urls: list[str] = []
    for entry in matched_entries:
        url = entry.file_url or ""
        if url.startswith("http"):
            http_urls.append(url)
    if task.source_file_url and task.source_file_url.startswith("http"):
        legacy_names = set(_source_name_candidates(task.source_file_name or ""))
        if not legacy_names or match_pool.intersection(legacy_names):
            if task.source_file_url not in http_urls:
                http_urls.append(task.source_file_url)

    for file_url in http_urls:
        try:
            upstream = requests.get(file_url, timeout=HTTP_FALLBACK_TIMEOUT_SECONDS)
            if upstream.status_code == 200:
                return Response(
                    content=upstream.content,
                    media_type=upstream.headers.get("content-type")
                    or guess_content_type(Path(disposition_name))
                    or "application/octet-stream",
                    headers={"Content-Disposition": _content_disposition(disposition_name)},
                )
        except Exception:
            continue

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source file is missing")


@router.get("/{task_id}/maps/{map_name:path}", summary="Get task map image (proxy-safe)")
def get_task_map_file(
    task_id: str,
    map_name: str,
    db: Session = Depends(get_db),
):
    task = task_service.get_task(db, task_id)
    if task:
        local_path = Path("storage/tasks") / task.id / "result" / "maps" / map_name
        if local_path.exists():
            media_type = guess_content_type(local_path) or "application/octet-stream"
            return FileResponse(path=local_path, media_type=media_type, filename=map_name)

    storage = ObjectStorageService()
    if storage.is_configured():
        key = f"tasks/{task_id}/result/maps/{map_name}"
        try:
            content, content_type = storage.download_bytes(key)
            return Response(
                content=content,
                media_type=content_type or guess_content_type(Path(map_name)) or "application/octet-stream",
                headers={"Content-Disposition": f'inline; filename="{map_name}"'},
            )
        except Exception:
            pass

    public_base = (settings.object_storage_public_base_url or "").rstrip("/")
    if public_base:
        public_url = f"{public_base}/tasks/{task_id}/result/maps/{quote(map_name)}"
        try:
            upstream = requests.get(public_url, timeout=60)
            if upstream.status_code == 200:
                return Response(
                    content=upstream.content,
                    media_type=upstream.headers.get("content-type")
                    or guess_content_type(Path(map_name))
                    or "application/octet-stream",
                    headers={"Content-Disposition": f'inline; filename="{map_name}"'},
                )
        except Exception:
            pass
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Map image is missing")


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED, summary="Create task")
async def create_task(
    source: str | None = Form(default=None),
    source_text: str | None = Form(default=None),
    files: list[UploadFile] | None = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TaskOut:
    uploaded_files = files or []
    normalized_source = source or ("file" if uploaded_files else "text")
    if normalized_source not in {"text", "file"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid source type")

    extracted_numbers: list[str] = []
    if source_text:
        extracted_numbers.extend(input_parser_service.extract_cadastral_numbers(source_text))

    for file in uploaded_files:
        content = await file.read()
        file.file.seek(0)
        extracted_numbers.extend(input_parser_service.parse_file_content(file.filename or "source.txt", content))

    numbers = list(dict.fromkeys(value.strip() for value in extracted_numbers if value.strip()))
    if not numbers:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="No cadastral numbers found")

    task = task_service.create_task(
        db,
        source=normalized_source,
        cadastral_numbers=numbers,
        created_by=current_user.name,
        source_text=source_text,
        files=uploaded_files,
    )
    task_emulation_service.ensure_worker(task.id)
    publish_tasks_snapshot_sync()
    return task_service.to_task_out(task)


@router.post("/preview", summary="Preview cadastral numbers from source payload")
async def preview_task_source(
    source_text: str | None = Form(default=None),
    files: list[UploadFile] | None = File(default=None),
    _: User = Depends(get_current_user),
) -> dict[str, list[str] | int]:
    extracted_numbers: list[str] = []
    if source_text:
        extracted_numbers.extend(input_parser_service.extract_cadastral_numbers(source_text))

    for file in (files or []):
        content = await file.read()
        file.file.seek(0)
        extracted_numbers.extend(input_parser_service.parse_file_content(file.filename or "source.txt", content))

    numbers = list(dict.fromkeys(value.strip() for value in extracted_numbers if value.strip()))
    return {
        "count": len(numbers),
        "numbers": numbers,
    }


@router.post("/{task_id}/stop", response_model=TaskOut, summary="Stop task")
def stop_task(
    task_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> TaskOut:
    task = task_service.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    updated = task_service.stop_task(db, task)
    publish_tasks_snapshot_sync()
    return task_service.to_task_out(updated)


@router.post("/{task_id}/run", response_model=TaskOut, summary="Run or resume task")
def run_task(
    task_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> TaskOut:
    task = task_service.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    updated = task_service.run_task(db, task)
    task_emulation_service.ensure_worker(updated.id)
    publish_tasks_snapshot_sync()
    return task_service.to_task_out(updated)


@router.post("/{task_id}/repeat", response_model=TaskOut, summary="Repeat task")
def repeat_task(
    task_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> TaskOut:
    source_task = task_service.get_task(db, task_id)
    if not source_task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    repeated = task_service.repeat_task(db, source_task)
    task_emulation_service.ensure_worker(repeated.id)
    publish_tasks_snapshot_sync()
    return task_service.to_task_out(repeated)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete task")
def remove_task(
    task_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> None:
    task = task_service.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    task_service.delete_task(db, task)
    publish_tasks_snapshot_sync()


@router.websocket("/ws/tasks")
async def tasks_ws(websocket: WebSocket) -> None:
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008)
        return
    try:
        payload = decode_token(token)
        if payload.get("type") != "access" or not payload.get("sub"):
            await websocket.close(code=1008)
            return
    except ValueError:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        return

