"""关键帧与命中数据访问。"""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.audit_frame import AuditFrame, AuditHit


def add_frame(
    session: Session,
    video_id: str,
    frame_index: int,
    timestamp: float,
    image_path: str,
    width: int | None = None,
    height: int | None = None,
    blur_score: float | None = None,
    phash: str | None = None,
    is_valid: bool = True,
    filtered_reason: str | None = None,
) -> AuditFrame:
    """新增一帧。"""
    values = dict(
        video_id=video_id,
        frame_index=frame_index,
        timestamp=timestamp,
        image_path=image_path,
        width=width,
        height=height,
        blur_score=blur_score,
        phash=phash,
        is_valid=is_valid,
        filtered_reason=filtered_reason,
    )
    return session.execute(insert(AuditFrame).values(**values).on_conflict_do_update(
        constraint="uq_audit_frame_video_frame", set_=values).returning(AuditFrame)).scalar_one()


def list_frames_by_video(session: Session, video_id: str) -> list[AuditFrame]:
    """列出某视频的全部帧（按 frame_index 排序）。"""
    stmt = (
        select(AuditFrame)
        .where(AuditFrame.video_id == video_id)
        .order_by(AuditFrame.frame_index)
    )
    return list(session.execute(stmt).scalars().all())


def list_valid_frames_by_video(session: Session, video_id: str) -> list[AuditFrame]:
    """列出某视频的有效帧。"""
    stmt = (
        select(AuditFrame)
        .where(AuditFrame.video_id == video_id, AuditFrame.is_valid.is_(True))
        .order_by(AuditFrame.frame_index)
    )
    return list(session.execute(stmt).scalars().all())


def delete_frames_by_video(session: Session, video_id: str) -> None:
    """删除某视频的全部帧（重试前清理）。"""
    session.execute(
        delete(AuditFrame).where(AuditFrame.video_id == video_id)
    )


def add_hit(
    session: Session,
    frame_id: int,
    milvus_id: int,
    similarity: float,
    source_id: str | None = None,
    label: str | None = None,
    reason: str | None = None,
    image_path: str | None = None,
) -> AuditHit:
    """新增一条帧级命中。"""
    values = dict(
        frame_id=frame_id,
        milvus_id=milvus_id,
        source_id=source_id,
        label=label,
        reason=reason,
        similarity=similarity,
        image_path=image_path,
    )
    return session.execute(insert(AuditHit).values(**values).on_conflict_do_update(
        constraint="uq_audit_hit_frame_milvus", set_=values).returning(AuditHit)).scalar_one()


def list_hits_by_frame(session: Session, frame_id: int) -> list[AuditHit]:
    """列出某帧的全部命中（按相似度降序）。"""
    stmt = (
        select(AuditHit)
        .where(AuditHit.frame_id == frame_id)
        .order_by(AuditHit.similarity.desc())
    )
    return list(session.execute(stmt).scalars().all())


def list_hits_by_video(session: Session, video_id: str) -> list[dict[str, Any]]:
    """列出某视频全部帧的命中（含 frame_index），返回字典列表。"""
    stmt = (
        select(AuditHit, AuditFrame.frame_index)
        .join(AuditFrame, AuditHit.frame_id == AuditFrame.id)
        .where(AuditFrame.video_id == video_id)
        .order_by(AuditHit.similarity.desc())
    )
    rows = session.execute(stmt).all()
    result: list[dict[str, Any]] = []
    for hit, frame_index in rows:
        result.append(
            {
                "frame_index": frame_index,
                "milvus_id": hit.milvus_id,
                "source_id": hit.source_id,
                "label": hit.label,
                "reason": hit.reason,
                "similarity": hit.similarity,
                "image_path": hit.image_path,
            }
        )
    return result
