"""SQLAlchemy 2.0 声明式基类与模型聚合导出。

注意：必须先定义 Base，再导入各模型子模块，以避免循环导入。
"""
from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """所有 ORM 模型的声明式基类。"""


# Base 已定义，现在安全导入各模型（它们会 from app.models import Base）
from app.models.audit_frame import AuditFrame, AuditHit  # noqa: E402
from app.models.audit_audio import AuditAudio, AudioCallLog  # noqa: E402
from app.models.audit_ad import AuditAd  # noqa: E402
from app.models.audit_result import AuditResult, ManualReview  # noqa: E402
from app.models.audit_task import AuditTask, TaskStepLog  # noqa: E402
from app.models.audit_video import AuditVideo  # noqa: E402
from app.models.knowledge_source import KnowledgeFrame, KnowledgeSource  # noqa: E402
from app.models.qwen_call_log import QwenCallLog  # noqa: E402


__all__ = [
    "Base",
    "AuditTask",
    "TaskStepLog",
    "AuditVideo",
    "AuditFrame",
    "AuditHit",
    "AuditAudio",
    "AudioCallLog",
    "AuditAd",
    "AuditResult",
    "ManualReview",
    "KnowledgeSource",
    "KnowledgeFrame",
    "QwenCallLog",
]
