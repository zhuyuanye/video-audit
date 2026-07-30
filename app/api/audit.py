"""视频审核 HTTP 接入层；审核本身只由队列 Worker 执行。"""
from __future__ import annotations

import hashlib
import mimetypes
import re
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.audit_ad import AuditAd
from app.models.audit_audio import AuditAudio
from app.models.audit_frame import AuditFrame, AuditHit
from app.models.audit_result import AuditResult
from app.models.audit_task import AuditTask, TaskStatus, TaskStepLog
from app.models.audit_video import AuditVideo
from app.models.qwen_call_log import QwenCallLog
from app.repositories import task_repository
from app.schemas.audit import AuditAccepted, AuditTaskResponse, RetryAccepted
from app.schemas.management import (
    AggregationLabelItem,
    AdIssueSummary,
    AdResultSummary,
    AudioEvidenceSegmentSummary,
    AudioResultSummary,
    AuditTaskDetailResponse,
    AuditTaskListItem,
    AuditTaskPage,
    AuditVideoMetadata,
    DashboardSummary,
    EvidenceFrameDetail,
    FinalResultSnapshot,
    QwenResultSummary,
    SimilarCaseDetail,
    TaskStepItem,
)
from app.schemas.result import AuditResultResponse, Evidence
from app.utils.file_utils import generate_safe_filename, get_subdir, safe_join

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])
_VIDEO_EXTENSIONS = frozenset({"mp4", "mov", "mkv", "avi", "webm", "flv", "mpeg", "mpg"})
_UUID_FILE = re.compile(r"^[0-9a-f]{32}\.[A-Za-z0-9]+$", re.IGNORECASE)
_PROCESSING_STATUSES = {
    TaskStatus.pending.value,
    TaskStatus.probing.value,
    TaskStatus.extracting.value,
    TaskStatus.embedding.value,
    TaskStatus.searching.value,
    TaskStatus.aggregating.value,
    TaskStatus.audio_reviewing.value,
    TaskStatus.reviewing.value,
}
_STEP_ORDER = [
    TaskStatus.pending.value,
    TaskStatus.probing.value,
    TaskStatus.extracting.value,
    TaskStatus.embedding.value,
    TaskStatus.searching.value,
    TaskStatus.aggregating.value,
    "audio_review",
    "ad_review",
    TaskStatus.reviewing.value,
    TaskStatus.completed.value,
]
_RETRY_STEP_ORDER = [
    TaskStatus.probing.value,
    TaskStatus.extracting.value,
    TaskStatus.embedding.value,
    TaskStatus.searching.value,
    TaskStatus.aggregating.value,
    "qwen_input",
    "audio_dispatch",
    "audio_review",
    "ad_review",
    "qwen_dispatch",
    TaskStatus.reviewing.value,
    "qwen_review",
]
_STEP_LABELS = {
    TaskStatus.pending.value: "任务创建",
    TaskStatus.probing.value: "元数据解析",
    TaskStatus.extracting.value: "抽帧过滤",
    TaskStatus.embedding.value: "CLIP 向量",
    TaskStatus.searching.value: "Milvus 检索",
    TaskStatus.aggregating.value: "帧级聚合",
    "audio_review": "音频审核",
    "ad_review": "广告业务审核",
    TaskStatus.reviewing.value: "Qwen-VL 复核",
    TaskStatus.completed.value: "结果生成",
}


def _enqueue(redis, queue_name: str, worker_module: str, function_name: str, *args: str) -> None:
    from importlib import import_module
    from rq import Queue

    function = getattr(import_module(worker_module), function_name)
    Queue(name=queue_name, connection=redis).enqueue(function, *args)


def _duration_ms(task: AuditTask) -> int | None:
    if task.started_at is None or task.finished_at is None:
        return None
    return max(0, int((task.finished_at - task.started_at).total_seconds() * 1000))


def _task_item(
    task: AuditTask,
    video: AuditVideo,
    result: AuditResult | None,
    audio: AuditAudio | None = None,
    ad: AuditAd | None = None,
) -> AuditTaskListItem:
    audio_skipped = bool(audio and (audio.status in {"skipped", "disabled"} or audio.provider == "disabled"))
    ad_skipped = bool(ad and ad.status in {"skipped", "disabled"})
    return AuditTaskListItem(
        task_id=task.task_id,
        video_id=task.video_id,
        external_video_id=video.external_video_id,
        filename=video.original_filename,
        duration_seconds=video.duration,
        status=task.status,
        progress=task.progress,
        risk=result.risk if result else None,
        label=result.label if result else None,
        confidence=result.confidence if result else None,
        need_human_review=task.status == TaskStatus.manual_review.value or bool(
            result.need_human_review if result else False
        ),
        created_at=task.created_at,
        updated_at=task.updated_at,
        duration_ms=_duration_ms(task),
        current_step=task.current_step,
        error=task.error_message,
        force_qwen_review=task.force_qwen_review,
        has_audio=video.has_audio,
        audio_status=audio.status if audio else None,
        audio_risk=None if audio_skipped or audio is None else audio.risk,
        audio_label=None if audio_skipped or audio is None else audio.label,
        audio_need_human_review=bool(audio.need_human_review if audio else False),
        ad_status=ad.status if ad else None,
        ad_risk=None if ad_skipped or ad is None else ad.risk,
        ad_label=None if ad_skipped or ad is None else ad.label,
        ad_risk_level=None if ad_skipped or ad is None else ad.risk_level,
        ad_need_human_review=bool(ad.need_human_review if ad else False),
    )


def _dashboard_summary(db: Session) -> DashboardSummary:
    rows = db.execute(
        select(AuditTask, AuditResult)
        .select_from(AuditTask)
        .outerjoin(AuditResult, AuditResult.video_id == AuditTask.video_id)
    ).all()
    today = date.today()
    total_today = sum(1 for task, _ in rows if task.created_at and task.created_at.date() == today)
    qwen_count, qwen_avg_ms = db.execute(
        select(func.count(QwenCallLog.id), func.avg(QwenCallLog.latency_ms))
    ).one()
    return DashboardSummary(
        total_today=total_today if total_today else len(rows),
        processing=sum(1 for task, _ in rows if task.status in _PROCESSING_STATUSES),
        completed=sum(1 for task, _ in rows if task.status == TaskStatus.completed.value),
        risk=sum(1 for _, result in rows if result is not None and result.risk),
        manual_review=sum(
            1
            for task, result in rows
            if task.status == TaskStatus.manual_review.value
            or (result is not None and result.need_human_review)
        ),
        qwen_calls=int(qwen_count or 0),
        qwen_average_latency_seconds=round(float(qwen_avg_ms or 0) / 1000, 2),
    )


def _result_snapshot(result: AuditResult | None) -> FinalResultSnapshot | None:
    if result is None:
        return None
    return FinalResultSnapshot(
        risk=result.risk,
        label=result.label,
        confidence=result.confidence,
        reason=result.reason,
        decision_source=result.decision_source,
        need_human_review=result.need_human_review,
        hit_frame_count=result.hit_frame_count,
        total_frame_count=result.total_frame_count,
        max_similarity=result.max_similarity,
        rule_score=result.confidence,
        candidate_label=result.candidate_label,
    )


def _video_metadata(video: AuditVideo) -> AuditVideoMetadata:
    video_path = Path(video.stored_path)
    return AuditVideoMetadata(
        video_url=f"/api/v1/audit/videos/{video.video_id}/media" if video_path.is_file() else None,
        external_video_id=video.external_video_id,
        callback_url=video.callback_url,
        width=video.width,
        height=video.height,
        frame_rate=video.frame_rate,
        codec=video.codec,
        file_size_mb=round(video.file_size / 1024 / 1024, 2) if video.file_size else None,
        has_audio=video.has_audio,
        advertiser_id=video.advertiser_id,
        product_name=video.product_name,
        industry_category=video.industry_category,
        landing_page_url=video.landing_page_url,
        target_audience=video.target_audience,
        ad_title=video.ad_title,
        qualification_status=video.qualification_status,
        pre_review_status=video.pre_review_status,
    )


def _similar_cases(result: AuditResult | None) -> list[SimilarCaseDetail]:
    if result is None or not isinstance(result.similar_cases, list):
        return []
    cases: list[SimilarCaseDetail] = []
    for item in result.similar_cases:
        if not isinstance(item, dict):
            continue
        cases.append(
            SimilarCaseDetail(
                source_id=item.get("source_id") or item.get("id"),
                label=item.get("label"),
                similarity=item.get("similarity"),
                reason=item.get("reason"),
            )
        )
    return cases


def _aggregation(db: Session, video_id: str, result: AuditResult | None) -> list[AggregationLabelItem]:
    rows = db.execute(
        select(AuditHit.label, func.max(AuditHit.similarity))
        .join(AuditFrame, AuditHit.frame_id == AuditFrame.id)
        .where(AuditFrame.video_id == video_id, AuditHit.label.is_not(None))
        .group_by(AuditHit.label)
    ).all()
    items = [
        AggregationLabelItem(label=label, score=min(1.0, max(0.0, float(score or 0))))
        for label, score in rows
        if label
    ]
    if not items and result and result.candidate_label:
        items.append(
            AggregationLabelItem(
                label=result.candidate_label,
                score=min(1.0, max(0.0, float(result.confidence or 0))),
            )
        )
    return sorted(items, key=lambda item: item.score, reverse=True)


def _evidence_frames(
    db: Session, video_id: str, result: AuditResult | None
) -> list[EvidenceFrameDetail]:
    frames = db.execute(select(AuditFrame).where(AuditFrame.video_id == video_id)).scalars().all()
    by_id = {frame.id: frame for frame in frames}
    by_index = {frame.frame_index: frame for frame in frames}
    evidence: list[EvidenceFrameDetail] = []
    if result is not None and isinstance(result.evidence_frames, list):
        for item in result.evidence_frames:
            if not isinstance(item, dict):
                continue
            filename = item.get("filename")
            has_evidence_file = False
            if isinstance(filename, str) and _UUID_FILE.fullmatch(filename):
                try:
                    path = safe_join(safe_join(get_subdir(get_settings().storage_data_dir, "evidence"), video_id), filename)
                    has_evidence_file = path.is_file()
                except ValueError:
                    has_evidence_file = False
            frame = by_id.get(item.get("frame_id")) or by_index.get(item.get("frame_index"))
            evidence.append(
                EvidenceFrameDetail(
                    frame_id=item.get("frame_id") or item.get("frame_index") or "-",
                    frame_index=item.get("frame_index") or (frame.frame_index if frame else None),
                    timestamp=item.get("timestamp") or (frame.timestamp if frame else None),
                    blur_score=frame.blur_score if frame else None,
                    similarity=item.get("similarity"),
                    hit_label=item.get("label") or result.candidate_label or result.label,
                    similar_case_id=item.get("source_id"),
                    evidence_url=(
                        f"/api/v1/audit/videos/{video_id}/evidence/{filename}"
                        if has_evidence_file
                        else None
                    ),
                )
            )
    if evidence:
        return evidence
    rows = db.execute(
        select(AuditFrame, AuditHit)
        .join(AuditHit, AuditHit.frame_id == AuditFrame.id)
        .where(AuditFrame.video_id == video_id)
        .order_by(AuditHit.similarity.desc())
        .limit(3)
    ).all()
    return [
        EvidenceFrameDetail(
            frame_id=frame.id,
            frame_index=frame.frame_index,
            timestamp=frame.timestamp,
            blur_score=frame.blur_score,
            similarity=hit.similarity,
            hit_label=hit.label,
            similar_case_id=hit.source_id,
        )
        for frame, hit in rows
    ]


def _steps(db: Session, task: AuditTask) -> list[TaskStepItem]:
    logs = db.execute(
        select(TaskStepLog).where(TaskStepLog.task_id == task.task_id)
    ).scalars().all()
    log_by_step = {log.step: log for log in logs}
    current = task.current_step or task.status
    current_index = _STEP_ORDER.index(current) if current in _STEP_ORDER else -1
    output: list[TaskStepItem] = []
    for index, step in enumerate(_STEP_ORDER):
        log = log_by_step.get(step)
        state: str
        if task.status == TaskStatus.completed.value:
            state = "done"
        elif log is not None and log.status == "completed":
            state = "done"
        elif log is not None and log.status == "failed":
            state = "failed"
        elif step == current or (task.status == step and task.status != TaskStatus.failed.value):
            state = "current"
        elif current_index >= 0 and index < current_index:
            state = "done"
        else:
            state = "waiting"
        duration = log.duration_ms if log is not None else None
        output.append(
            TaskStepItem(
                name=step,
                label=_STEP_LABELS[step],
                state=state,  # type: ignore[arg-type]
                duration_seconds=round(duration / 1000) if duration is not None else None,
            )
        )
    return output


def _qwen_summary(db: Session, task: AuditTask) -> QwenResultSummary | None:
    log = db.execute(
        select(QwenCallLog)
        .where((QwenCallLog.task_id == task.task_id) | (QwenCallLog.video_id == task.video_id))
        .order_by(QwenCallLog.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if log is None:
        settings = get_settings()
        return QwenResultSummary(model=settings.qwen_model, prompt_version=settings.qwen_prompt_version)
    return QwenResultSummary(
        model=log.model,
        prompt_version=log.prompt_version,
        latency_ms=log.latency_ms,
        status=log.status,
        retry_count=log.retry_count,
    )


def _audio_summary(audio: AuditAudio | None) -> AudioResultSummary | None:
    if audio is None:
        return None
    skipped = audio.status in {"skipped", "disabled"} or audio.provider == "disabled"
    segments: list[AudioEvidenceSegmentSummary] = []
    if isinstance(audio.evidence_segments, list):
        for item in audio.evidence_segments:
            if not isinstance(item, dict):
                continue
            segments.append(
                AudioEvidenceSegmentSummary(
                    start=item.get("start"),
                    end=item.get("end"),
                    text=item.get("text"),
                    label=item.get("label"),
                    keyword=item.get("keyword"),
                )
            )
    return AudioResultSummary(
        status=audio.status,
        provider=audio.provider,
        model=audio.model,
        prompt_version=audio.prompt_version,
        language=audio.language,
        transcript=audio.transcript,
        risk=None if skipped else audio.risk,
        label=None if skipped else audio.label,
        reason=audio.reason,
        confidence=None if skipped else audio.confidence,
        need_human_review=audio.need_human_review,
        evidence_segments=segments,
    )


def _ad_summary(ad: AuditAd | None) -> AdResultSummary | None:
    if ad is None:
        return None
    skipped = ad.status in {"skipped", "disabled"}
    issues: list[AdIssueSummary] = []
    if isinstance(ad.issues, list):
        for item in ad.issues:
            if not isinstance(item, dict):
                continue
            issues.append(
                AdIssueSummary(
                    code=item.get("code"),
                    label=item.get("label"),
                    level=item.get("level"),
                    reason=item.get("reason"),
                    confidence=item.get("confidence"),
                    evidence=item.get("evidence"),
                )
            )
    return AdResultSummary(
        status=ad.status,
        risk=None if skipped else ad.risk,
        risk_level=None if skipped else ad.risk_level,
        label=None if skipped else ad.label,
        reason=ad.reason,
        confidence=None if skipped else ad.confidence,
        need_human_review=ad.need_human_review,
        missing_materials=[str(item) for item in ad.missing_materials or []],
        reject_reasons=[str(item) for item in ad.reject_reasons or []],
        issues=issues,
    )


def _task_detail(
    db: Session,
    task: AuditTask,
    video: AuditVideo,
    result: AuditResult | None,
    audio: AuditAudio | None = None,
    ad: AuditAd | None = None,
) -> AuditTaskDetailResponse:
    return AuditTaskDetailResponse(
        task=_task_item(task, video, result, audio, ad),
        video=_video_metadata(video),
        final_result=_result_snapshot(result),
        qwen_result=_qwen_summary(db, task),
        audio_result=_audio_summary(audio),
        ad_result=_ad_summary(ad),
        evidence_frames=_evidence_frames(db, video.video_id, result),
        similar_cases=_similar_cases(result),
        aggregation=_aggregation(db, video.video_id, result),
        steps=_steps(db, task),
    )


@router.get("/tasks", response_model=AuditTaskPage)
def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
    status_filter: str | None = Query(None, alias="status"),
    risk: bool | None = Query(None),
    label: str | None = Query(None),
    manual_review: bool | None = Query(None),
    created_from: datetime | None = Query(None),
    created_to: datetime | None = Query(None),
    db: Session = Depends(get_db),
) -> AuditTaskPage:
    stmt = (
        select(AuditTask, AuditVideo, AuditResult, AuditAudio, AuditAd)
        .join(AuditVideo, AuditTask.video_id == AuditVideo.video_id)
        .outerjoin(AuditResult, AuditResult.video_id == AuditTask.video_id)
        .outerjoin(AuditAudio, AuditAudio.video_id == AuditTask.video_id)
        .outerjoin(AuditAd, AuditAd.video_id == AuditTask.video_id)
    )
    count_stmt = (
        select(func.count(AuditTask.id))
        .select_from(AuditTask)
        .join(AuditVideo, AuditTask.video_id == AuditVideo.video_id)
        .outerjoin(AuditResult, AuditResult.video_id == AuditTask.video_id)
        .outerjoin(AuditAudio, AuditAudio.video_id == AuditTask.video_id)
        .outerjoin(AuditAd, AuditAd.video_id == AuditTask.video_id)
    )
    if status_filter:
        stmt = stmt.where(AuditTask.status == status_filter)
        count_stmt = count_stmt.where(AuditTask.status == status_filter)
    if risk is not None:
        stmt = stmt.where(AuditResult.risk.is_(risk))
        count_stmt = count_stmt.where(AuditResult.risk.is_(risk))
    if label:
        stmt = stmt.where(AuditResult.label == label)
        count_stmt = count_stmt.where(AuditResult.label == label)
    if manual_review is not None:
        condition = (AuditTask.status == TaskStatus.manual_review.value) | (
            AuditResult.need_human_review.is_(True)
        )
        if manual_review:
            stmt = stmt.where(condition)
            count_stmt = count_stmt.where(condition)
        else:
            stmt = stmt.where(AuditTask.status != TaskStatus.manual_review.value).where(
                (AuditResult.need_human_review.is_(False)) | (AuditResult.id.is_(None))
            )
            count_stmt = count_stmt.where(AuditTask.status != TaskStatus.manual_review.value).where(
                (AuditResult.need_human_review.is_(False)) | (AuditResult.id.is_(None))
            )
    if created_from is not None:
        stmt = stmt.where(AuditTask.created_at >= created_from)
        count_stmt = count_stmt.where(AuditTask.created_at >= created_from)
    if created_to is not None:
        stmt = stmt.where(AuditTask.created_at <= created_to)
        count_stmt = count_stmt.where(AuditTask.created_at <= created_to)
    rows = db.execute(
        stmt.order_by(AuditTask.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    total = db.execute(count_stmt).scalar_one()
    return AuditTaskPage(
        items=[_task_item(task, video, result, audio, ad) for task, video, result, audio, ad in rows],
        page=page,
        page_size=page_size,
        total=total,
        summary=_dashboard_summary(db),
    )


@router.get("/tasks/{task_id}/detail", response_model=AuditTaskDetailResponse)
def get_task_detail(task_id: str, db: Session = Depends(get_db)) -> AuditTaskDetailResponse:
    row = db.execute(
        select(AuditTask, AuditVideo, AuditResult, AuditAudio, AuditAd)
        .join(AuditVideo, AuditTask.video_id == AuditVideo.video_id)
        .outerjoin(AuditResult, AuditResult.video_id == AuditTask.video_id)
        .outerjoin(AuditAudio, AuditAudio.video_id == AuditTask.video_id)
        .outerjoin(AuditAd, AuditAd.video_id == AuditTask.video_id)
        .where(AuditTask.task_id == task_id)
    ).first()
    if row is None:
        raise HTTPException(404, "task not found")
    task, video, result, audio, ad = row
    return _task_detail(db, task, video, result, audio, ad)


@router.post("/videos", response_model=AuditAccepted, status_code=status.HTTP_202_ACCEPTED)
def upload_video(
    file: Annotated[UploadFile, File(...)],
    external_video_id: Annotated[str | None, Form(max_length=128)] = None,
    callback_url: Annotated[str | None, Form(max_length=2048)] = None,
    force_qwen_review: Annotated[bool, Form()] = False,
    advertiser_id: Annotated[str | None, Form(max_length=128)] = None,
    product_name: Annotated[str | None, Form(max_length=256)] = None,
    industry_category: Annotated[str | None, Form(max_length=128)] = None,
    landing_page_url: Annotated[str | None, Form(max_length=2048)] = None,
    target_audience: Annotated[str | None, Form(max_length=128)] = None,
    ad_title: Annotated[str | None, Form(max_length=256)] = None,
    qualification_status: Annotated[str | None, Form(max_length=32)] = None,
    pre_review_status: Annotated[str | None, Form(max_length=32)] = None,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
) -> AuditAccepted:
    settings = get_settings()
    original = file.filename or ""
    extension = Path(original).suffix.lower().lstrip(".")
    if extension not in _VIDEO_EXTENSIONS:
        raise HTTPException(415, "unsupported video extension")
    if callback_url:
        parsed = urlparse(callback_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(422, "callback_url must be an http(s) URL")
    if landing_page_url:
        parsed = urlparse(landing_page_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(422, "landing_page_url must be an http(s) URL")
    video_id, task_id = uuid.uuid4().hex, uuid.uuid4().hex
    target = get_subdir(settings.storage_data_dir, "uploads") / generate_safe_filename(extension)
    max_bytes = settings.video_max_file_size_mb * 1024 * 1024
    size, digest = 0, hashlib.sha256()
    try:
        with target.open("wb") as output:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, "video file exceeds the size limit")
                digest.update(chunk)
                output.write(chunk)
        video = AuditVideo(video_id=video_id, external_video_id=external_video_id,
                           callback_url=callback_url, original_filename=original,
                           stored_path=str(target), file_hash=digest.hexdigest(), file_size=size,
                           status=TaskStatus.pending.value,
                           advertiser_id=advertiser_id, product_name=product_name,
                           industry_category=industry_category, landing_page_url=landing_page_url,
                           target_audience=target_audience, ad_title=ad_title,
                           qualification_status=qualification_status,
                           pre_review_status=pre_review_status)
        task = AuditTask(task_id=task_id, video_id=video_id, status=TaskStatus.pending.value,
                         progress=0, force_qwen_review=force_qwen_review)
        db.add_all([video, task])
        db.commit()
    except HTTPException:
        db.rollback()
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        db.rollback()
        target.unlink(missing_ok=True)
        raise HTTPException(500, "unable to store video") from exc
    try:
        _enqueue(redis, "audit_queue", "app.workers.audit_worker", "process_audit_task", task_id)
    except Exception as exc:
        task.status, task.error_message = TaskStatus.failed.value, "audit queue unavailable"
        db.commit()
        raise HTTPException(503, "audit task could not be queued") from exc
    return AuditAccepted(task_id=task_id, video_id=video_id, status=TaskStatus.pending.value)


@router.get("/tasks/{task_id}", response_model=AuditTaskResponse)
def get_task(task_id: str, db: Session = Depends(get_db)) -> AuditTaskResponse:
    task = db.execute(select(AuditTask).where(AuditTask.task_id == task_id)).scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "task not found")
    return AuditTaskResponse.from_task(task)


@router.post("/tasks/{task_id}/retry", response_model=RetryAccepted)
def retry_task(task_id: str, db: Session = Depends(get_db), redis=Depends(get_redis)) -> RetryAccepted:
    task = db.execute(select(AuditTask).where(AuditTask.task_id == task_id)).scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "task not found")
    if task.status not in {TaskStatus.failed.value, TaskStatus.manual_review.value}:
        raise HTTPException(409, "only failed or manual_review tasks can be retried")
    task.status, task.progress, task.error_message = TaskStatus.pending.value, 0, None
    task.retry_count += 1
    db.commit()
    try:
        qwen_stage = (task.current_step or "").lower() in {
            "reviewing", "qwen", "qwen_dispatch", "qwen_review", "qwen_dispatching"
        }
        audio_stage = (task.current_step or "").lower() in {"audio_review", "audio_dispatch", "audio_reviewing"}
        ad_stage = (task.current_step or "").lower() == "ad_review"
        if qwen_stage:
            _enqueue(redis, "qwen_queue", "app.workers.qwen_worker", "process_qwen_review", task_id)
        elif audio_stage:
            if (task.current_step or "").lower() == "audio_review":
                _enqueue(redis, "audio_queue", "app.workers.audio_worker", "process_audio_review", task_id)
            else:
                _enqueue(redis, "audit_queue", "app.workers.audit_worker", "process_audit_task", task_id)
        elif ad_stage:
            _enqueue(redis, "audit_queue", "app.workers.audit_worker", "process_audit_task", task_id)
        else:
            _enqueue(redis, "audit_queue", "app.workers.audit_worker", "process_audit_task", task_id)
    except Exception as exc:
        task.status, task.error_message = TaskStatus.failed.value, "audit queue unavailable"
        db.commit()
        raise HTTPException(503, "audit task could not be queued") from exc
    return RetryAccepted(task_id=task_id, status=TaskStatus.pending.value)


@router.post("/tasks/{task_id}/steps/{step}/retry", response_model=RetryAccepted)
def retry_task_step(
    task_id: str,
    step: str,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
) -> RetryAccepted:
    task = db.execute(select(AuditTask).where(AuditTask.task_id == task_id)).scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "task not found")
    if step not in _RETRY_STEP_ORDER:
        raise HTTPException(422, "unsupported retry step")
    index = _RETRY_STEP_ORDER.index(step)
    reset = _RETRY_STEP_ORDER[index:]
    task_repository.reset_steps(db, task_id, reset, {"retry_requested_from": step})
    if step.startswith("qwen"):
        status_value = TaskStatus.reviewing
    elif step in {"audio_review", "audio_dispatch"}:
        status_value = TaskStatus.audio_reviewing
    elif step == "ad_review":
        status_value = TaskStatus.reviewing
    else:
        status_value = TaskStatus(step)
    task_repository.update_status(
        db,
        task_id,
        status_value,
        current_step=step,
        error_message=None,
        increment_retry=True,
    )
    db.commit()
    try:
        if step == "qwen_review":
            _enqueue(redis, "qwen_queue", "app.workers.qwen_worker", "process_qwen_review", task_id)
        elif step == "audio_review":
            _enqueue(redis, "audio_queue", "app.workers.audio_worker", "process_audio_review", task_id)
        else:
            _enqueue(redis, "audit_queue", "app.workers.audit_worker", "process_audit_task", task_id)
    except Exception as exc:
        task.status, task.error_message = TaskStatus.failed.value, "audit queue unavailable"
        db.commit()
        raise HTTPException(503, "audit task could not be queued") from exc
    return RetryAccepted(task_id=task_id, status=status_value.value)


@router.get("/videos/{video_id}/media")
def original_video(video_id: str, db: Session = Depends(get_db)):
    video = db.execute(select(AuditVideo).where(AuditVideo.video_id == video_id)).scalar_one_or_none()
    if video is None:
        raise HTTPException(404, "video not found")
    path = Path(video.stored_path)
    if not path.is_file():
        raise HTTPException(404, "video file not found")
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=video.original_filename or path.name)


@router.get("/videos/{video_id}/result", response_model=AuditResultResponse)
def get_result(video_id: str, db: Session = Depends(get_db)) -> AuditResultResponse:
    result = db.execute(select(AuditResult).where(AuditResult.video_id == video_id)).scalar_one_or_none()
    if result is None:
        raise HTTPException(404, "result not found")
    audio = db.execute(select(AuditAudio).where(AuditAudio.video_id == video_id)).scalar_one_or_none()
    ad = db.execute(select(AuditAd).where(AuditAd.video_id == video_id)).scalar_one_or_none()
    def controlled_evidence(raw: object) -> list[Evidence] | None:
        if not isinstance(raw, list):
            return None
        output: list[Evidence] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            filename = item.get("filename")
            if not isinstance(filename, str) or not _UUID_FILE.fullmatch(filename):
                continue
            frame_id = item.get("frame_id")
            if frame_id is None:
                continue
            output.append(Evidence(frame_id=frame_id, timestamp=item.get("timestamp"),
                                   similarity=item.get("similarity"),
                                   evidence_url=f"/api/v1/audit/videos/{video_id}/evidence/{filename}"))
        return output

    raw = {"video_id": result.video_id, "task_id": result.task_id, "risk": result.risk,
           "label": result.label, "reason": result.reason, "confidence": result.confidence,
           "decision_source": result.decision_source, "need_human_review": result.need_human_review,
           "total_frame_count": result.total_frame_count, "hit_frame_count": result.hit_frame_count,
           "max_similarity": result.max_similarity, "candidate_label": result.candidate_label,
           "evidence_frames": controlled_evidence(result.evidence_frames),
           "similar_cases": result.similar_cases,
           "audio_result": _audio_summary(audio).model_dump(mode="json") if audio else None,
           "ad_result": _ad_summary(ad).model_dump(mode="json") if ad else None,
           "created_at": result.created_at}
    return AuditResultResponse.model_validate(raw)


@router.get("/videos/{video_id}/evidence/{filename}")
def evidence(video_id: str, filename: str, db: Session = Depends(get_db)):
    if not re.fullmatch(r"[0-9a-f]{32}", video_id, re.IGNORECASE) or not _UUID_FILE.fullmatch(filename):
        raise HTTPException(404, "evidence not found")
    base = get_subdir(get_settings().storage_data_dir, "evidence")
    try:
        directory = safe_join(base, video_id)
        path = safe_join(directory, filename)
    except ValueError as exc:
        raise HTTPException(404, "evidence not found") from exc
    if not path.is_file():
        raise HTTPException(404, "evidence not found")
    result = db.execute(select(AuditResult).where(AuditResult.video_id == video_id)).scalar_one_or_none()
    allowed = result is not None and isinstance(result.evidence_frames, list) and any(
        isinstance(item, dict) and item.get("filename") == filename for item in result.evidence_frames
    )
    if not allowed:
        raise HTTPException(404, "evidence not found")
    return FileResponse(path)
