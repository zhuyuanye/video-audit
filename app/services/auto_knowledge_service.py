"""Automatic knowledge-base ingestion from confirmed risk evidence."""
from __future__ import annotations

import uuid
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge_source import KnowledgeSource
from app.utils.file_utils import compute_sha256, generate_safe_filename, get_subdir


@dataclass(frozen=True)
class AutoKnowledgePlan:
    source_ids: tuple[str, ...]
    created_count: int
    skipped_count: int


def should_auto_ingest(
    *,
    risk: bool,
    label: str | None,
    confidence: float | None,
    need_human_review: bool,
    manual_confirmed: bool,
    settings: Any,
) -> bool:
    if not getattr(settings, "auto_knowledge_ingest_enabled", True):
        return False
    if not risk or not label or label == "正常":
        return False
    if manual_confirmed:
        return True
    if getattr(settings, "auto_knowledge_require_manual_confirmation", False):
        return False
    if need_human_review:
        return False
    return (confidence or 0.0) >= getattr(settings, "auto_knowledge_min_confidence", 0.85)


def auto_source_id(video_id: str, frame_index: object, label: str) -> str:
    key = f"video-audit:auto-knowledge:{video_id}:{frame_index}:{label}"
    return uuid.uuid5(uuid.NAMESPACE_URL, key).hex


def _evidence_path(settings: Any, video_id: str, item: dict[str, Any]) -> Path | None:
    candidates: list[Path] = []
    data_dir = Path(getattr(settings, "storage_data_dir", "./data"))
    raw = item.get("file_path") or item.get("image_path")
    if isinstance(raw, str) and raw:
        path = Path(raw)
        candidates.append(path)
        if not path.is_absolute():
            candidates.append(data_dir / path)
    filename = item.get("filename")
    if isinstance(filename, str) and filename:
        candidates.append(data_dir / "evidence" / video_id / filename)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def stage_evidence_for_auto_knowledge(
    session: Session,
    *,
    settings: Any,
    video_id: str,
    evidence_frames: Iterable[Any],
    label: str,
    reason: str,
    origin: str,
) -> AutoKnowledgePlan:
    knowledge_dir = get_subdir(getattr(settings, "storage_data_dir", "./data"), "knowledge") / "auto"
    source_ids: list[str] = []
    skipped = 0
    for fallback_index, item in enumerate(evidence_frames):
        if not isinstance(item, dict):
            skipped += 1
            continue
        source_path = _evidence_path(settings, video_id, item)
        if source_path is None:
            skipped += 1
            continue
        frame_index = item.get("frame_index", item.get("frame_id", fallback_index))
        source_id = auto_source_id(video_id, frame_index, label)
        existing = session.execute(
            select(KnowledgeSource).where(KnowledgeSource.source_id == source_id)
        ).scalar_one_or_none()
        if existing is not None and existing.status != "failed":
            skipped += 1
            continue
        extension = source_path.suffix.lower().lstrip(".") or "jpg"
        knowledge_dir.mkdir(parents=True, exist_ok=True)
        target = knowledge_dir / generate_safe_filename(extension)
        try:
            shutil.copy2(source_path, target)
            digest = compute_sha256(target)
        except OSError:
            target.unlink(missing_ok=True)
            skipped += 1
            continue
        source = existing or KnowledgeSource(source_id=source_id, source_type="image")
        if existing is None:
            session.add(source)
        source.external_source_id = f"{origin}:{video_id}:{frame_index}"
        source.label = label
        source.reason = reason[:1024]
        source.status = "processing"
        source.file_path = str(target)
        source.file_hash = digest
        source.desired_enabled = True
        source_ids.append(source_id)
    return AutoKnowledgePlan(tuple(source_ids), len(source_ids), skipped)


def enqueue_auto_knowledge(redis_client: Any, source_ids: Iterable[str]) -> int:
    from rq import Queue
    from app.workers.knowledge_worker import process_knowledge_source

    queue = Queue(name="audit_queue", connection=redis_client)
    count = 0
    for source_id in source_ids:
        queue.enqueue(process_knowledge_source, source_id)
        count += 1
    return count
