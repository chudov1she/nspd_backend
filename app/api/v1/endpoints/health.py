from fastapi import APIRouter

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/ping", summary="Ping the server")
def ping() -> dict[str, str]:
    return {"message": "pong"}
