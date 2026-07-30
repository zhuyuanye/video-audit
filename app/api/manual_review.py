"""人工复核管理接口。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import _task_detail
from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.audit_ad import AuditAd
from app.models.audit_audio import AuditAudio
from app.models.audit_result import AuditResult, ManualReview
from app.models.audit_task import AuditTask, TaskStatus
from app.models.audit_video import AuditVideo
from app.models.knowledge_source import KnowledgeFrame, KnowledgeSource
from app.repositories import result_repository, task_repository
from app.schemas.management import ManualReviewPage, ManualReviewSubmit, ManualReviewSubmitResponse

router = APIRouter(prefix="/api/v1/manual-reviews", tags=["manual-review"])


def _enqueue_knowledge(redis, *args) -> None:
    from importlib import import_module
    from rq import Queue

    function_name = "set_knowledge_source_enabled" if len(args) == 2 else "process_knowledge_source"
    function = getattr(import_module("app.workers.knowledge_worker"), function_name)
    Queue(name="audit_queue", connection=redis).enqueue(function, *args)


@router.get("/pending", response_model=ManualReviewPage)
def list_pending_manual_reviews(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ManualReviewPage:
    """列出待人工复核任务，并返回前端详情页所需的聚合数据。"""
    items = []
    seen: set[str] = set()

    review_rows = db.execute(
        select(ManualReview, AuditTask, AuditVideo, AuditResult, AuditAudio, AuditAd)
        .join(AuditVideo, ManualReview.video_id == AuditVideo.video_id)
        .outerjoin(AuditTask, ManualReview.task_id == AuditTask.task_id)
        .outerjoin(AuditResult, AuditResult.video_id == ManualReview.video_id)
        .outerjoin(AuditAudio, AuditAudio.video_id == ManualReview.video_id)
        .outerjoin(AuditAd, AuditAd.video_id == ManualReview.video_id)
        .where(ManualReview.status == "pending")
        .order_by(ManualReview.created_at.desc())
        .limit(limit)
    ).all()
    for _, task, video, result, audio, ad in review_rows:
        if task is None or video.video_id in seen:
            continue
        seen.add(video.video_id)
        items.append(_task_detail(db, task, video, result, audio, ad))

    if len(items) < limit:
        task_rows = db.execute(
            select(AuditTask, AuditVideo, AuditResult, AuditAudio, AuditAd)
            .join(AuditVideo, AuditTask.video_id == AuditVideo.video_id)
            .outerjoin(AuditResult, AuditResult.video_id == AuditTask.video_id)
            .outerjoin(AuditAudio, AuditAudio.video_id == AuditTask.video_id)
            .outerjoin(AuditAd, AuditAd.video_id == AuditTask.video_id)
            .where(AuditTask.status == TaskStatus.manual_review.value)
            .order_by(AuditTask.updated_at.desc())
            .limit(limit)
        ).all()
        for task, video, result, audio, ad in task_rows:
            if video.video_id in seen:
                continue
            seen.add(video.video_id)
            items.append(_task_detail(db, task, video, result, audio, ad))
            if len(items) >= limit:
                break

    return ManualReviewPage(items=items, total=len(items))


@router.post("/{video_id}/request", response_model=ManualReviewSubmitResponse)
def request_manual_review(
    video_id: str,
    db: Session = Depends(get_db),
) -> ManualReviewSubmitResponse:
    """将任意审核视频推入人工复核队列。"""
    video = db.execute(select(AuditVideo).where(AuditVideo.video_id == video_id)).scalar_one_or_none()
    if video is None:
        raise HTTPException(404, "video not found")
    task = db.execute(
        select(AuditTask)
        .where(AuditTask.video_id == video_id)
        .order_by(AuditTask.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    existing = result_repository.get_by_video_id(db, video_id)
    result_repository.create_manual_review(
        db,
        video_id,
        task_id=task.task_id if task else None,
        reason="人工介入复核",
        status="pending",
    )
    result_repository.upsert_result(
        db,
        video_id,
        task_id=task.task_id if task else None,
        risk=existing.risk if existing else True,
        label=existing.label if existing else None,
        reason=existing.reason if existing else "人工介入复核",
        confidence=existing.confidence if existing else None,
        decision_source=existing.decision_source if existing else "manual_review",
        need_human_review=True,
        total_frame_count=existing.total_frame_count if existing else None,
        hit_frame_count=existing.hit_frame_count if existing else None,
        max_similarity=existing.max_similarity if existing else None,
        candidate_label=existing.candidate_label if existing else None,
        evidence_frames=existing.evidence_frames if existing else None,
        similar_cases=existing.similar_cases if existing else None,
    )
    if task is not None:
        task_repository.update_status(
            db,
            task.task_id,
            TaskStatus.manual_review,
            current_step="manual_review",
            error_message="人工介入复核",
        )
    db.commit()
    return ManualReviewSubmitResponse(
        ok=True,
        video_id=video_id,
        status="pending",
        message=f"{video_id} 已进入人工复核",
    )


@router.post("/{video_id}", response_model=ManualReviewSubmitResponse)
def submit_manual_review(
    video_id: str,
    payload: ManualReviewSubmit,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
) -> ManualReviewSubmitResponse:
    """提交人工复核结果；人工结论优先级高于自动结论。"""
    settings = get_settings()
    video = db.execute(select(AuditVideo).where(AuditVideo.video_id == video_id)).scalar_one_or_none()
    if video is None:
        raise HTTPException(404, "video not found")
    task = db.execute(
        select(AuditTask)
        .where(AuditTask.video_id == video_id)
        .order_by(AuditTask.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    existing = result_repository.get_by_video_id(db, video_id)

    if payload.decision == "risk":
        reviewed_risk = True
        reviewed_label = payload.label or (existing.label if existing else None)
        if not reviewed_label or reviewed_label not in settings.allowed_risk_labels or reviewed_label == "正常":
            raise HTTPException(422, "risk decision requires a configured non-normal label")
        review_status = "completed"
        task_status = TaskStatus.completed
        need_human_review = False
        result_label = reviewed_label
        result_reason = payload.reason
    elif payload.decision == "pass":
        reviewed_risk = False
        reviewed_label = "正常"
        review_status = "completed"
        task_status = TaskStatus.completed
        need_human_review = False
        result_label = "正常"
        result_reason = payload.reason
    else:
        reviewed_risk = None
        reviewed_label = payload.label
        review_status = "pending"
        task_status = TaskStatus.manual_review
        need_human_review = True
        result_label = payload.label or (existing.label if existing else None)
        result_reason = payload.reason

    result_repository.create_manual_review(
        db,
        video_id,
        task_id=task.task_id if task else None,
        reason=payload.reason,
        status=review_status,
        reviewed_risk=reviewed_risk,
    )
    result_repository.update_manual_review(
        db,
        video_id,
        status=review_status,
        reviewer=payload.reviewer,
        reviewed_label=reviewed_label,
        reviewed_note=payload.reason,
        reviewed_risk=reviewed_risk,
        reviewed_at=datetime.now(timezone.utc).replace(tzinfo=None) if review_status == "completed" else None,
    )
    result_repository.upsert_result(
        db,
        video_id,
        task_id=task.task_id if task else None,
        risk=bool(reviewed_risk) if reviewed_risk is not None else (existing.risk if existing else True),
        label=result_label,
        reason=result_reason,
        confidence=1.0 if review_status == "completed" else (existing.confidence if existing else None),
        decision_source="manual_review",
        need_human_review=need_human_review,
        total_frame_count=existing.total_frame_count if existing else None,
        hit_frame_count=existing.hit_frame_count if existing else None,
        max_similarity=existing.max_similarity if existing else None,
        candidate_label=existing.candidate_label if existing else result_label,
        evidence_frames=existing.evidence_frames if existing else None,
        similar_cases=existing.similar_cases if existing else None,
    )
    knowledge_jobs: list[tuple[object, ...]] = []
    action_notes: list[str] = []
    auto_or_requested = payload.add_to_knowledge or bool(
        getattr(settings, "auto_knowledge_ingest_enabled", True)
    )
    if review_status == "completed" and reviewed_risk and auto_or_requested and existing:
        from app.services.auto_knowledge_service import should_auto_ingest, stage_evidence_for_auto_knowledge
        if should_auto_ingest(
            risk=True,
            label=result_label,
            confidence=1.0,
            need_human_review=False,
            manual_confirmed=True,
            settings=settings,
        ):
            plan = stage_evidence_for_auto_knowledge(
                db,
                settings=settings,
                video_id=video_id,
                evidence_frames=existing.evidence_frames or [],
                label=result_label or "",
                reason=payload.reason,
                origin="manual",
            )
            knowledge_jobs.extend((source_id,) for source_id in plan.source_ids)
            if plan.created_count:
                action_notes.append(f"已提交 {plan.created_count} 张证据入库")
    if payload.mark_similar_case_wrong and existing:
        disabled = 0
        for item in existing.similar_cases or []:
            if not isinstance(item, dict):
                continue
            source_id = item.get("source_id")
            if not isinstance(source_id, str):
                continue
            source = db.execute(
                select(KnowledgeSource).where(KnowledgeSource.source_id == source_id)
            ).scalar_one_or_none()
            if source is None or source.status == "deleted":
                continue
            source.status = "disabled"
            source.desired_enabled = False
            frames = db.execute(
                select(KnowledgeFrame).where(KnowledgeFrame.source_id == source_id)
            ).scalars().all()
            for frame in frames:
                frame.enabled = False
            knowledge_jobs.append((source_id, False))
            disabled += 1
        if disabled:
            action_notes.append(f"已提交 {disabled} 个相似案例禁用")
    if task is not None:
        task_repository.update_status(
            db,
            task.task_id,
            task_status,
            current_step="completed" if task_status == TaskStatus.completed else "manual_review",
            error_message=None if task_status == TaskStatus.completed else payload.reason,
            finished_at=datetime.now(timezone.utc).replace(tzinfo=None) if task_status == TaskStatus.completed else None,
        )
    db.commit()
    queue_warnings = 0
    for job in knowledge_jobs:
        try:
            _enqueue_knowledge(redis, *job)
        except Exception:
            queue_warnings += 1
    if queue_warnings:
        action_notes.append(f"{queue_warnings} 个知识库动作入队失败")
    suffix = f"（{'；'.join(action_notes)}）" if action_notes else ""
    return ManualReviewSubmitResponse(
        ok=True,
        video_id=video_id,
        status=review_status,
        message=f"{video_id} 已提交人工复核结果{suffix}",
    )
