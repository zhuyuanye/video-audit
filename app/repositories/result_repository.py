"""审核结果与人工复核数据访问。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.audit_result import AuditResult, ManualReview


def upsert_result(
    session: Session,
    video_id: str,
    task_id: str | None = None,
    risk: bool = False,
    label: str | None = None,
    reason: str | None = None,
    confidence: float | None = None,
    decision_source: str = "system_fallback",
    need_human_review: bool = False,
    total_frame_count: int | None = None,
    hit_frame_count: int | None = None,
    max_similarity: float | None = None,
    candidate_label: str | None = None,
    evidence_frames: list | None = None,
    similar_cases: list | None = None,
) -> AuditResult:
    """插入或更新审核结果（按 video_id 幂等）。"""
    fields: dict[str, Any] = {
        "task_id": task_id,
        "risk": risk,
        "label": label,
        "reason": reason,
        "confidence": confidence,
        "decision_source": decision_source,
        "need_human_review": need_human_review,
        "total_frame_count": total_frame_count,
        "hit_frame_count": hit_frame_count,
        "max_similarity": max_similarity,
        "candidate_label": candidate_label,
        "evidence_frames": evidence_frames,
        "similar_cases": similar_cases,
    }
    stmt = insert(AuditResult).values(video_id=video_id, **fields).on_conflict_do_update(
        index_elements=[AuditResult.video_id], set_=fields).returning(AuditResult)
    return session.execute(stmt).scalar_one()


def get_by_video_id(session: Session, video_id: str) -> AuditResult | None:
    """按 video_id 查询审核结果。"""
    stmt = select(AuditResult).where(AuditResult.video_id == video_id)
    return session.execute(stmt).scalar_one_or_none()


def create_manual_review(
    session: Session,
    video_id: str,
    task_id: str | None = None,
    reason: str | None = None,
    status: str = "pending",
    reviewed_risk: bool | None = None,
) -> ManualReview:
    """创建人工复核记录。"""
    values = dict(
        video_id=video_id,
        task_id=task_id,
        reason=reason,
        status=status,
        reviewed_risk=reviewed_risk,
    )
    stmt = insert(ManualReview).values(**values).on_conflict_do_update(
        index_elements=[ManualReview.video_id],
        set_={"task_id": task_id, "reason": reason, "status": status, "reviewed_risk": reviewed_risk},
    ).returning(ManualReview)
    return session.execute(stmt).scalar_one()


def list_pending_reviews(session: Session) -> list[ManualReview]:
    """列出待处理的人工复核。"""
    stmt = select(ManualReview).where(ManualReview.status == "pending")
    return list(session.execute(stmt).scalars().all())


def get_manual_review_by_video(
    session: Session, video_id: str
) -> ManualReview | None:
    """按 video_id 查询人工复核记录。"""
    stmt = select(ManualReview).where(ManualReview.video_id == video_id)
    return session.execute(stmt).scalar_one_or_none()


def update_manual_review(
    session: Session,
    video_id: str,
    status: str,
    reviewer: str | None = None,
    reviewed_label: str | None = None,
    reviewed_note: str | None = None,
    reviewed_risk: bool | None = None,
    reviewed_at: datetime | None = None,
) -> None:
    """更新人工复核结论。"""
    values: dict[str, Any] = {"status": status}
    for key, value in (("reviewer", reviewer), ("reviewed_label", reviewed_label),
                       ("reviewed_note", reviewed_note), ("reviewed_risk", reviewed_risk),
                       ("reviewed_at", reviewed_at)):
        if value is not None:
            values[key] = value
    session.execute(update(ManualReview).where(ManualReview.video_id == video_id).values(**values))
