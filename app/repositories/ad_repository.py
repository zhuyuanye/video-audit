"""广告业务审核数据访问。"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_ad import AuditAd


def get_by_video_id(session: Session, video_id: str) -> AuditAd | None:
    stmt = select(AuditAd).where(AuditAd.video_id == video_id)
    return session.execute(stmt).scalar_one_or_none()


def upsert_ad(
    session: Session,
    video_id: str,
    task_id: str | None = None,
    **fields: Any,
) -> AuditAd:
    """按 video_id 幂等写入广告业务审核记录。"""
    ad = get_by_video_id(session, video_id)
    if ad is None:
        ad = AuditAd(ad_id=uuid.uuid4().hex, video_id=video_id, task_id=task_id, **fields)
        session.add(ad)
        session.flush()
        return ad
    ad.task_id = task_id
    for key, value in fields.items():
        if hasattr(ad, key):
            setattr(ad, key, value)
    session.flush()
    return ad
