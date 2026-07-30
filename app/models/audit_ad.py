"""广告投放审核模型。"""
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


class AuditAd(Base):
    """每个待审核视频对应的一条广告业务审核记录。"""

    __tablename__ = "audit_ad"
    __table_args__ = (UniqueConstraint("video_id", name="uq_audit_ad_video"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ad_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    video_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("audit_video.video_id", ondelete="CASCADE"),
        nullable=False,
    )
    task_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("audit_task.task_id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    risk: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(32), nullable=True)
    label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    need_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    missing_materials: Mapped[list | None] = mapped_column(JSON, nullable=True)
    reject_reasons: Mapped[list | None] = mapped_column(JSON, nullable=True)
    issues: Mapped[list | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    video = relationship("AuditVideo", back_populates="ad_review")
