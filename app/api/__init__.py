"""API 路由模块。"""

from app.api.audit import router as audit_router
from app.api.health import router as health_router
from app.api.knowledge import router as knowledge_router

__all__ = ["audit_router", "health_router", "knowledge_router"]
