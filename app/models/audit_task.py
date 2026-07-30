"""审核任务模型：AuditTask、TaskStepLog 及任务状态枚举。"""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class TaskStatus(str, Enum):
    """任务状态。"""

    pending = "pending"
    probing = "probing"
    extracting = "extracting"
    embedding = "embedding"
    searching = "searching"
    aggregating = "aggregating"
    audio_reviewing = "audio_reviewing"
    reviewing = "reviewing"
    completed = "completed"
    failed = "failed"
    manual_review = "manual_review"


# 步骤 -> 进度百分比映射（文档 5.2.2）
TASK_PROGRESS: dict[TaskStatus, int] = {
    TaskStatus.pending: 0,
    TaskStatus.probing: 10,
    TaskStatus.extracting: 20,
    TaskStatus.embedding: 45,
    TaskStatus.searching: 60,
    TaskStatus.aggregating: 75,
    TaskStatus.audio_reviewing: 80,
    TaskStatus.reviewing: 85,
    TaskStatus.completed: 100,
    TaskStatus.failed: 0,
    TaskStatus.manual_review: 85,
}


class AuditTask(Base):
    """审核任务。"""

    __tablename__ = "audit_task"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    video_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("audit_video.video_id"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=TaskStatus.pending.value
    )
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    force_qwen_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    video = relationship("AuditVideo", back_populates="tasks")


class TaskStepLog(Base):
    """任务步骤日志，支撑幂等重试跳过已完成步骤。"""

    __tablename__ = "task_step_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("audit_task.task_id", ondelete="CASCADE"),
        nullable=False,
    )
    step: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("task_id", "step", name="uq_task_step_log_task_step"),
    )
