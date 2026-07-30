"""知识库素材与知识库帧模型。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, BigInteger, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class KnowledgeSource(Base):
    """历史违规素材（图片或视频）。"""

    __tablename__ = "knowledge_source"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    external_source_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="processing"
    )
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    desired_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    frames = relationship(
        "KnowledgeFrame", back_populates="source", cascade="all, delete-orphan"
    )


class KnowledgeFrame(Base):
    """知识库关键帧，vector_id 对应 Milvus 主键。"""

    __tablename__ = "knowledge_frame"
    __table_args__ = (UniqueConstraint("source_id", "frame_index", name="uq_knowledge_frame_source_frame"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("knowledge_source.source_id", ondelete="CASCADE"),
        nullable=False,
    )
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[float | None] = mapped_column(Float, nullable=True)
    image_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    vector_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    source = relationship("KnowledgeSource", back_populates="frames")
