"""健康检查端点（文档 11.3）。

- GET /health/live：仅进程存活。
- GET /health/ready：检查 PostgreSQL、Redis、Milvus、文件目录；任一失败返回 503。
  不调用 Qwen-VL。重依赖（pymilvus）在端点函数内部延迟导入。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.utils.file_utils import init_data_dirs

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    """存活检查：仅进程是否运行。"""
    return {"status": "ok"}


@router.get("/ready")
def ready() -> JSONResponse:
    """就绪检查：PostgreSQL / Redis / Milvus / 文件目录。"""
    settings = get_settings()
    components: dict[str, Any] = {}
    all_ok = True

    # PostgreSQL
    try:
        from sqlalchemy import text

        from app.dependencies import _get_engine

        engine = _get_engine(settings.database_url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        components["postgres"] = {"status": "ok"}
    except Exception as exc:  # noqa: BLE001
        all_ok = False
        components["postgres"] = {"status": "error", "code": "POSTGRES_UNAVAILABLE"}

    # Redis
    try:
        from app.dependencies import get_redis

        client = get_redis()
        if client.ping():
            components["redis"] = {"status": "ok"}
        else:
            raise RuntimeError("redis ping 返回 False")
    except Exception as exc:  # noqa: BLE001
        all_ok = False
        components["redis"] = {"status": "error", "code": "REDIS_UNAVAILABLE"}

    # Milvus（延迟导入 pymilvus）
    try:
        from pymilvus import MilvusClient

        client = MilvusClient(uri=settings.milvus_uri)
        # get_load_state 用于探测连通性
        state = client.get_load_state(collection_name=settings.milvus_collection)
        state_name = str(state.get("state", state)).lower()
        if state_name not in {"loaded", "loadstate.loaded", "3"}:
            raise RuntimeError("collection not loaded")
        components["milvus"] = {"status": "ok"}
    except Exception as exc:  # noqa: BLE001
        all_ok = False
        components["milvus"] = {"status": "error", "code": "MILVUS_NOT_LOADED"}

    # 文件目录可写
    try:
        init_data_dirs(settings.storage_data_dir)
        # 写探针文件验证可写
        probe = (
            __import__("pathlib").Path(settings.storage_data_dir) / ".health_probe"
        )
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        components["storage"] = {"status": "ok"}
    except Exception as exc:  # noqa: BLE001
        all_ok = False
        components["storage"] = {"status": "error", "code": "STORAGE_UNAVAILABLE"}

    body: dict[str, Any] = {"status": "ok" if all_ok else "error", "components": components}
    code = status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=code, content=body)
