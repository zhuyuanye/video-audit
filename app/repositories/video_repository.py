"""审核视频数据访问。"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_video import AuditVideo


def create_video(
    session: Session,
    video_id: str,
    stored_path: str,
    original_filename: str | None = None,
    external_video_id: str | None = None,
    callback_url: str | None = None,
    file_hash: str | None = None,
    file_size: int | None = None,
    advertiser_id: str | None = None,
    product_name: str | None = None,
    industry_category: str | None = None,
    landing_page_url: str | None = None,
    target_audience: str | None = None,
    ad_title: str | None = None,
    qualification_status: str | None = None,
    pre_review_status: str | None = None,
    status: str = "pending",
) -> AuditVideo:
    """创建视频记录。"""
    video = AuditVideo(
        video_id=video_id,
        stored_path=stored_path,
        original_filename=original_filename,
        external_video_id=external_video_id,
        callback_url=callback_url,
        file_hash=file_hash,
        file_size=file_size,
        advertiser_id=advertiser_id,
        product_name=product_name,
        industry_category=industry_category,
        landing_page_url=landing_page_url,
        target_audience=target_audience,
        ad_title=ad_title,
        qualification_status=qualification_status,
        pre_review_status=pre_review_status,
        status=status,
    )
    session.add(video)
    session.flush()
    return video


def get_by_video_id(session: Session, video_id: str) -> AuditVideo | None:
    """按 video_id 查询。"""
    stmt = select(AuditVideo).where(AuditVideo.video_id == video_id)
    return session.execute(stmt).scalar_one_or_none()


def get_by_file_hash(session: Session, file_hash: str) -> AuditVideo | None:
    """按文件哈希查询（用于去重）。"""
    stmt = select(AuditVideo).where(AuditVideo.file_hash == file_hash)
    return session.execute(stmt).scalar_one_or_none()


def update_metadata(
    session: Session, video_id: str, **fields: Any
) -> None:
    """更新 ffprobe 解析得到的元数据字段。"""
    video = get_by_video_id(session, video_id)
    if video is None:
        return
    for key, value in fields.items():
        if hasattr(video, key):
            setattr(video, key, value)


def update_status(session: Session, video_id: str, status: str) -> None:
    """更新视频状态。"""
    video = get_by_video_id(session, video_id)
    if video is not None:
        video.status = status
