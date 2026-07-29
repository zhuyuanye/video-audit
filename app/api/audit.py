"""视频审核 HTTP 接入层；审核本身只由队列 Worker 执行。"""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.audit_result import AuditResult
from app.models.audit_task import AuditTask, TaskStatus
from app.models.audit_video import AuditVideo
from app.schemas.audit import AuditAccepted, AuditTaskResponse, RetryAccepted
from app.schemas.result import AuditResultResponse, Evidence, SimilarCase
from app.utils.file_utils import generate_safe_filename, get_subdir, safe_join

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])
_VIDEO_EXTENSIONS = frozenset({"mp4", "mov", "mkv", "avi", "webm", "flv", "mpeg", "mpg"})
_UUID_FILE = re.compile(r"^[0-9a-f]{32}\.[A-Za-z0-9]+$", re.IGNORECASE)


def _enqueue(redis, queue_name: str, worker_module: str, function_name: str, *args: str) -> None:
    from importlib import import_module
    from rq import Queue

    function = getattr(import_module(worker_module), function_name)
    Queue(name=queue_name, connection=redis).enqueue(function, *args)


@router.post("/videos", response_model=AuditAccepted, status_code=status.HTTP_202_ACCEPTED)
def upload_video(
    file: Annotated[UploadFile, File(...)],
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
) -> AuditAccepted:
    settings = get_settings()
    original = file.filename or ""
    extension = Path(original).suffix.lower().lstrip(".")
    if extension not in _VIDEO_EXTENSIONS:
        raise HTTPException(415, "unsupported video extension")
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
        video = AuditVideo(video_id=video_id, original_filename=original,
                           stored_path=str(target), file_hash=digest.hexdigest(), file_size=size,
                           status=TaskStatus.pending.value)
        task = AuditTask(task_id=task_id, video_id=video_id, status=TaskStatus.pending.value,
                         progress=0)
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
        if qwen_stage:
            _enqueue(redis, "qwen_queue", "app.workers.qwen_worker", "process_qwen_review", task_id)
        else:
            _enqueue(redis, "audit_queue", "app.workers.audit_worker", "process_audit_task", task_id)
    except Exception as exc:
        task.status, task.error_message = TaskStatus.failed.value, "audit queue unavailable"
        db.commit()
        raise HTTPException(503, "audit task could not be queued") from exc
    return RetryAccepted(task_id=task_id, status=TaskStatus.pending.value)


@router.get("/videos/{video_id}/result", response_model=AuditResultResponse)
def get_result(video_id: str, db: Session = Depends(get_db)) -> AuditResultResponse:
    result = db.execute(select(AuditResult).where(AuditResult.video_id == video_id)).scalar_one_or_none()
    if result is None:
        raise HTTPException(404, "result not found")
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
           "similar_cases": result.similar_cases, "created_at": result.created_at}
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
