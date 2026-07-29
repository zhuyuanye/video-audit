"""审核结果与人工复核模型。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class AuditResult(Base):
    """视频级最终审核结果。每个 video_id 仅一条。"""

    __tablename__ = "audit_result"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("audit_video.video_id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    task_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("audit_task.task_id", ondelete="SET NULL"), nullable=True)
    risk: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    decision_source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="system_fallback"
    )
    need_human_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    total_frame_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hit_frame_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    candidate_label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    evidence_frames: Mapped[list | None] = mapped_column(JSON, nullable=True)
    similar_cases: Mapped[list | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    video = relationship("AuditVideo", back_populates="result")


class ManualReview(Base):
    """人工复核记录。"""

    __tablename__ = "manual_review"
    __table_args__ = (UniqueConstraint("video_id", name="uq_manual_review_video"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("audit_video.video_id", ondelete="CASCADE"),
        nullable=False,
    )
    task_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("audit_task.task_id", ondelete="SET NULL"), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending"
    )
    reviewer: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_note: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    reviewed_risk: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
