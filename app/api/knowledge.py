"""知识库素材接入 API。"""
from __future__ import annotations

import hashlib
import mimetypes
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.knowledge_source import KnowledgeFrame, KnowledgeSource
from app.schemas.knowledge import (
    KnowledgeAccepted,
    KnowledgeItem,
    KnowledgePage,
    KnowledgeSummary,
    KnowledgeUpdate,
)
from app.utils.file_utils import generate_safe_filename, get_subdir

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])
_IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png", "webp", "bmp"})
_VIDEO_EXTENSIONS = frozenset({"mp4", "mov", "mkv", "avi", "webm"})


def _enqueue(redis, *args) -> None:
    from importlib import import_module
    from rq import Queue
    if len(args) == 2 and args[1] == "delete":
        function_name = "delete_knowledge_source"
        queue_args = (args[0],)
    elif len(args) == 2:
        function_name = "set_knowledge_source_enabled"
        queue_args = args
    else:
        function_name = "process_knowledge_source"
        queue_args = args
    function = getattr(import_module("app.workers.knowledge_worker"), function_name)
    Queue(name="audit_queue", connection=redis).enqueue(function, *queue_args)


def _save_source(file: UploadFile, source_type: str, db: Session, redis, allowed: frozenset[str],
                 label: str | None, reason: str | None, external_source_id: str | None,
                 enabled: bool) -> KnowledgeAccepted:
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
        source = KnowledgeSource(source_id=source_id, external_source_id=external_source_id,
                                 source_type=source_type, label=label, reason=reason,
                                 status="processing", file_path=str(target),
                                 file_hash=digest.hexdigest(), desired_enabled=enabled)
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


def _preview_url(item: KnowledgeSource, frames: list[KnowledgeFrame]) -> str | None:
    frame = next((frame for frame in frames if frame.image_path), None)
    path = Path(frame.image_path) if frame is not None and frame.image_path else Path(item.file_path or "")
    return f"/api/v1/knowledge/items/{item.source_id}/preview" if path.is_file() else None


@router.post("/images", response_model=KnowledgeAccepted, status_code=202)
def upload_image(
    file: Annotated[UploadFile, File(...)],
    label: Annotated[str | None, Form(max_length=128)] = None,
    reason: Annotated[str | None, Form(max_length=1024)] = None,
    external_source_id: Annotated[str | None, Form(max_length=128)] = None,
    enabled: Annotated[bool, Form()] = True,
    label_query: Annotated[str | None, Query(alias="label")] = None,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
):
    return _save_source(file, "image", db, redis, _IMAGE_EXTENSIONS, label or label_query, reason,
                        external_source_id, enabled)


@router.post("/videos", response_model=KnowledgeAccepted, status_code=202)
def upload_knowledge_video(
    file: Annotated[UploadFile, File(...)],
    label: Annotated[str | None, Form(max_length=128)] = None,
    reason: Annotated[str | None, Form(max_length=1024)] = None,
    external_source_id: Annotated[str | None, Form(max_length=128)] = None,
    enabled: Annotated[bool, Form()] = True,
    label_query: Annotated[str | None, Query(alias="label")] = None,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
):
    return _save_source(file, "video", db, redis, _VIDEO_EXTENSIONS, label or label_query, reason,
                        external_source_id, enabled)


@router.get("/items", response_model=KnowledgePage)
def list_items(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               label: str | None = Query(None),
               status_filter: str | None = Query(None, alias="status"),
               source_type: str | None = Query(None),
               source_id: str | None = Query(None),
               db: Session = Depends(get_db)):
    settings = get_settings()
    clip_model_version = getattr(settings, "clip_model_version", "ViT-B-32/openai")
    milvus_collection = getattr(settings, "milvus_collection", "risk_frame_embeddings")
    query = select(KnowledgeSource)
    count_query = select(func.count()).select_from(KnowledgeSource)
    if status_filter:
        query = query.where(KnowledgeSource.status == status_filter)
        count_query = count_query.where(KnowledgeSource.status == status_filter)
    else:
        query = query.where(KnowledgeSource.status != "deleted")
        count_query = count_query.where(KnowledgeSource.status != "deleted")
    if label:
        query = query.where(KnowledgeSource.label == label)
        count_query = count_query.where(KnowledgeSource.label == label)
    if source_type:
        query = query.where(KnowledgeSource.source_type == source_type)
        count_query = count_query.where(KnowledgeSource.source_type == source_type)
    if source_id:
        query = query.where(
            (KnowledgeSource.source_id == source_id) | (KnowledgeSource.external_source_id == source_id)
        )
        count_query = count_query.where(
            (KnowledgeSource.source_id == source_id) | (KnowledgeSource.external_source_id == source_id)
        )
    items = db.execute(query.order_by(KnowledgeSource.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).scalars().all()
    total = db.execute(count_query).scalar_one()
    output: list[KnowledgeItem] = []
    for item in items:
        frames = db.execute(
            select(KnowledgeFrame).where(KnowledgeFrame.source_id == item.source_id)
        ).scalars().all()
        output.append(
            KnowledgeItem(
                source_id=item.source_id,
                external_source_id=item.external_source_id,
                source_type=item.source_type,
                label=item.label,
                reason=item.reason,
                status=item.status,
                frame_count=len(frames),
                model_version=frames[0].model_version if frames else clip_model_version,
                enabled=any(frame.enabled for frame in frames) if frames else item.status == "enabled",
                preview_url=_preview_url(item, frames),
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    status_rows = db.execute(
        select(KnowledgeSource.status, func.count(KnowledgeSource.id)).group_by(KnowledgeSource.status)
    ).all()
    status_counts = {status: count for status, count in status_rows}
    summary = KnowledgeSummary(
        enabled=int(status_counts.get("enabled", 0)),
        processing=int(status_counts.get("processing", 0)),
        disabled=int(status_counts.get("disabled", 0)),
        failed=int(status_counts.get("failed", 0)),
        deleted=int(status_counts.get("deleted", 0)),
        model_version=clip_model_version,
        collection=milvus_collection,
    )
    return KnowledgePage(items=output, page=page, page_size=page_size, total=total, summary=summary)


@router.patch("/items/{item_id}", response_model=KnowledgeAccepted)
def update_item(item_id: str, payload: KnowledgeUpdate, db: Session = Depends(get_db), redis=Depends(get_redis)):
    source = db.execute(select(KnowledgeSource).where(KnowledgeSource.source_id == item_id)).scalar_one_or_none()
    if source is None:
        raise HTTPException(404, "knowledge source not found")
    source.desired_enabled = payload.enabled
    db.commit()
    try:
        _enqueue(redis, source.source_id, payload.enabled)
    except Exception as exc:
        raise HTTPException(503, "knowledge update could not be queued") from exc
    return KnowledgeAccepted(source_id=source.source_id, status="processing")


@router.delete("/items/{item_id}", response_model=KnowledgeAccepted)
def delete_item(item_id: str, db: Session = Depends(get_db), redis=Depends(get_redis)):
    source = db.execute(select(KnowledgeSource).where(KnowledgeSource.source_id == item_id)).scalar_one_or_none()
    if source is None:
        raise HTTPException(404, "knowledge source not found")
    source.status = "deleted"
    source.desired_enabled = False
    frames = db.execute(select(KnowledgeFrame).where(KnowledgeFrame.source_id == item_id)).scalars().all()
    for frame in frames:
        frame.enabled = False
    db.commit()
    try:
        _enqueue(redis, source.source_id, "delete")
    except Exception as exc:
        raise HTTPException(503, "knowledge delete could not be queued") from exc
    return KnowledgeAccepted(source_id=source.source_id, status="deleted")


@router.get("/items/{item_id}/preview")
def preview_item(item_id: str, db: Session = Depends(get_db)):
    source = db.execute(select(KnowledgeSource).where(KnowledgeSource.source_id == item_id)).scalar_one_or_none()
    if source is None or source.status == "deleted":
        raise HTTPException(404, "knowledge source not found")
    frame = db.execute(
        select(KnowledgeFrame)
        .where(KnowledgeFrame.source_id == item_id, KnowledgeFrame.image_path.is_not(None))
        .order_by(KnowledgeFrame.frame_index)
        .limit(1)
    ).scalar_one_or_none()
    path = Path(frame.image_path) if frame is not None and frame.image_path else Path(source.file_path or "")
    if not path.is_file():
        raise HTTPException(404, "preview not found")
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=path.name)
