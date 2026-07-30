"""API 路由模块。"""

from app.api.audit import router as audit_router
from app.api.health import router as health_router
from app.api.knowledge import router as knowledge_router
from app.api.manual_review import router as manual_review_router
from app.api.system import router as system_router

__all__ = [
    "audit_router",
    "health_router",
    "knowledge_router",
    "manual_review_router",
    "system_router",
]
