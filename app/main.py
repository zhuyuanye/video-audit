"""FastAPI 应用入口。

启动导入链：app.main -> app.api.health -> app.models / app.config / app.utils。
顶层不导入 cv2/torch/open_clip/pymilvus/scenedetect，保证 API 容器轻量启动。
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.audit import router as audit_router
from app.api.knowledge import router as knowledge_router
from app.api.manual_review import router as manual_review_router
from app.api.system import router as system_router
from app.config import get_settings
from app.utils.file_utils import init_data_dirs
from app.utils.logging_utils import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """应用生命周期：启动时配置日志、初始化数据目录。"""
    settings = get_settings()
    configure_logging(log_level=settings.log_level, service="video-audit")
    init_data_dirs(settings.storage_data_dir)
    yield


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用。"""
    app = FastAPI(title="video-audit", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(audit_router)
    app.include_router(knowledge_router)
    app.include_router(manual_review_router)
    app.include_router(system_router)
    return app


app = create_app()
