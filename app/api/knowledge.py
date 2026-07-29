"""知识库素材接入 API。"""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.knowledge_source import KnowledgeFrame, KnowledgeSource
from app.schemas.knowledge import KnowledgeAccepted, KnowledgeItem, KnowledgePage, KnowledgeUpdate
from app.utils.file_utils import generate_safe_filename, get_subdir

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])
_IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png", "webp", "bmp"})
_VIDEO_EXTENSIONS = frozenset({"mp4", "mov", "mkv", "avi", "webm"})


def _enqueue(redis, *args) -> None:
    from importlib import import_module
    from rq import Queue
    function_name = "set_knowledge_source_enabled" if len(args) == 2 else "process_knowledge_source"
    function = getattr(import_module("app.workers.knowledge_worker"), function_name)
    Queue(name="audit_queue", connection=redis).enqueue(function, *args)


def _save_source(file: UploadFile, source_type: str, db: Session, redis, allowed: frozenset[str],
                 label: str | None, reason: str | None) -> KnowledgeAccepted:
    extension = Path(file.filename or "").suffix.lower().lstrip(".")
    settings = get_settings()
    if extension not in allowed:
        raise HTTPException(415, "unsupported file extension")
    if not label or label not in settings.allowed_risk_labels or label == "正常":
        raise HTTPException(422, "label must be a configured non-normal risk label")
    source_id = uuid.uuid4().hex
    target = get_subdir(settings.storage_data_dir, "knowledge") / generate_safe_filename(extension)
    digest, size = hashlib.sha256(), 0
    try:
        max_bytes = settings.video_max_file_size_mb * 1024 * 1024
        with target.open("wb") as output:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, "knowledge file exceeds the size limit")
                digest.update(chunk); output.write(chunk)
        source = KnowledgeSource(source_id=source_id, source_type=source_type, label=label,
                                 reason=reason, status="processing", file_path=str(target),
                                 file_hash=digest.hexdigest())
        db.add(source); db.commit()
    except HTTPException:
        db.rollback(); target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        db.rollback(); target.unlink(missing_ok=True)
        raise HTTPException(500, "unable to store knowledge source") from exc
    try:
        _enqueue(redis, source_id)
    except Exception as exc:
        source.status = "failed"; db.commit()
        raise HTTPException(503, "knowledge source could not be queued") from exc
    return KnowledgeAccepted(source_id=source_id, status="processing")


@router.post("/images", response_model=KnowledgeAccepted, status_code=202)
def upload_image(file: Annotated[UploadFile, File(...)], label: str | None = None,
                 reason: str | None = None, db: Session = Depends(get_db), redis=Depends(get_redis)):
    return _save_source(file, "image", db, redis, _IMAGE_EXTENSIONS, label, reason)


@router.post("/videos", response_model=KnowledgeAccepted, status_code=202)
def upload_knowledge_video(file: Annotated[UploadFile, File(...)], label: str | None = None,
                           reason: str | None = None, db: Session = Depends(get_db), redis=Depends(get_redis)):
    return _save_source(file, "video", db, redis, _VIDEO_EXTENSIONS, label, reason)


@router.get("/items", response_model=KnowledgePage)
def list_items(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               status_filter: str | None = Query(None, alias="status"), db: Session = Depends(get_db)):
    query = select(KnowledgeSource)
    count_query = select(func.count()).select_from(KnowledgeSource)
    if status_filter:
        query = query.where(KnowledgeSource.status == status_filter)
        count_query = count_query.where(KnowledgeSource.status == status_filter)
    items = db.execute(query.order_by(KnowledgeSource.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).scalars().all()
    total = db.execute(count_query).scalar_one()
    return KnowledgePage(items=[KnowledgeItem.model_validate(item) for item in items], page=page, page_size=page_size, total=total)


@router.patch("/items/{item_id}", response_model=KnowledgeAccepted)
def update_item(item_id: str, payload: KnowledgeUpdate, db: Session = Depends(get_db), redis=Depends(get_redis)):
    source = db.execute(select(KnowledgeSource).where(KnowledgeSource.source_id == item_id)).scalar_one_or_none()
    if source is None:
        raise HTTPException(404, "knowledge source not found")
    db.commit()
    try:
        _enqueue(redis, source.source_id, payload.enabled)
    except Exception as exc:
        raise HTTPException(503, "knowledge update could not be queued") from exc
    return KnowledgeAccepted(source_id=source.source_id, status="processing")
