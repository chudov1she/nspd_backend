from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.init_db import init_db
from app.services.task_socketio_service import socketio_mount_app


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


fastapi_app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Base backend for users management and health checks.",
    lifespan=lifespan,
    openapi_tags=[
        {"name": "health", "description": "Service availability checks."},
        {"name": "auth", "description": "Authentication and JWT token issuing."},
        {"name": "users", "description": "Users CRUD endpoints protected by Bearer token."},
        {"name": "tasks", "description": "Tasks lifecycle, statuses and emulation controls."},
    ],
)

fastapi_app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

fastapi_app.include_router(api_router, prefix=settings.api_prefix)

Path("storage/tasks").mkdir(parents=True, exist_ok=True)
fastapi_app.mount("/storage/tasks", StaticFiles(directory="storage/tasks"), name="task-storage")

app = socketio_mount_app(fastapi_app)
