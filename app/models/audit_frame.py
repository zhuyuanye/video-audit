"""关键帧与帧级检索命中模型。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, func, BigInteger
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class AuditFrame(Base):
    """抽取的关键帧及其质量过滤信息。"""

    __tablename__ = "audit_frame"
    __table_args__ = (UniqueConstraint("video_id", "frame_index", name="uq_audit_frame_video_frame"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("audit_video.video_id", ondelete="CASCADE"),
        nullable=False,
    )
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[float] = mapped_column(Float, nullable=False)
    image_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    blur_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    phash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    filtered_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    video = relationship("AuditVideo", back_populates="frames")
    hits = relationship("AuditHit", back_populates="frame", cascade="all, delete-orphan")


class AuditHit(Base):
    """单帧 Milvus 检索命中。similarity 存相似度（非距离）。"""

    __tablename__ = "audit_hit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    frame_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("audit_frame.id", ondelete="CASCADE"),
        nullable=False,
    )
    milvus_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    __table_args__ = (UniqueConstraint("frame_id", "milvus_id", name="uq_audit_hit_frame_milvus"),)
    source_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    similarity: Mapped[float] = mapped_column(Float, nullable=False)
    image_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    frame = relationship("AuditFrame", back_populates="hits")
