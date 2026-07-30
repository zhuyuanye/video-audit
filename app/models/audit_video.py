"""审核视频元数据模型。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class AuditVideo(Base):
    """待审核视频及其 ffprobe 解析元数据。"""

    __tablename__ = "audit_video"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    external_video_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    callback_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(512), nullable=True)
    stored_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 广告投放业务字段
    advertiser_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    product_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    industry_category: Mapped[str | None] = mapped_column(String(128), nullable=True)
    landing_page_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    target_audience: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ad_title: Mapped[str | None] = mapped_column(String(256), nullable=True)
    qualification_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pre_review_status: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # ffprobe 解析字段
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    frame_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    bit_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_audio: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    tasks = relationship("AuditTask", back_populates="video")
    frames = relationship("AuditFrame", back_populates="video")
    result = relationship("AuditResult", back_populates="video", uselist=False)
    audio = relationship("AuditAudio", back_populates="video", uselist=False)
    ad_review = relationship("AuditAd", back_populates="video", uselist=False)
