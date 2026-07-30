"""Knowledge-base ingestion worker; consumed from audit_queue."""
from __future__ import annotations

import hashlib
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.repositories import knowledge_repository
from app.utils.process_utils import detach_stdin


@contextmanager
def _session() -> Iterator[Any]:
    session = next(get_db())
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _stable_vector_id(source_id: str, frame_index: int) -> int:
    value = int.from_bytes(hashlib.sha256(f"{source_id}:{frame_index}".encode()).digest()[:8], "big")
    return max(1, value & ((1 << 63) - 1))


def _retry(operation: Any, attempts: int = 3) -> Any:
    """Retry transient FFmpeg/CLIP/Milvus calls, then preserve the failure."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt + 1 < attempts:
                time.sleep(0.1 * (2 ** attempt))
    assert last is not None
    raise last


def _set_vector_enabled(milvus: Any, vector_id: int, enabled: bool) -> None:
    if not enabled and hasattr(milvus, "disable_knowledge_frame"):
        _retry(lambda: milvus.disable_knowledge_frame(vector_id))
        return
    _retry(lambda: milvus.client.upsert(
        collection_name=milvus.settings.milvus_collection,
        data=[{"id": int(vector_id), "enabled": bool(enabled),
               "model_version": milvus.settings.clip_model_version}],
        partial_update=True,
    ))


def set_knowledge_source_enabled(source_id: str, enabled: bool) -> None:
    """批量切换素材的 PG 帧与 Milvus 向量状态，不重新执行入库。"""
    settings = get_settings()
    session = next(get_db())
    try:
        source = knowledge_repository.get_by_source_id(session, source_id)
        if source is None:
            raise ValueError(f"unknown knowledge source: {source_id}")
        from app.services.milvus_service import MilvusService
        milvus = MilvusService(settings)
        frames = knowledge_repository.list_frames_by_source(session, source_id)
        previous = [(frame.vector_id, frame.enabled) for frame in frames]
        previous_status = source.status
        changed: list[int] = []
        try:
            source.desired_enabled = enabled
            for vector_id, old_enabled in previous:
                _set_vector_enabled(milvus, vector_id, enabled)
                changed.append(vector_id)
                knowledge_repository.set_frame_enabled(session, vector_id, enabled)
            knowledge_repository.update_source_status(session, source_id, "enabled" if enabled else "disabled")
            session.commit()
        except Exception:
            session.rollback()
            # Restore Milvus first; PG rollback restores the old source/frame state.
            for vector_id, old_enabled in previous:
                if vector_id in changed:
                    _set_vector_enabled(milvus, vector_id, old_enabled)
            source.status = previous_status
            for vector_id, old_enabled in previous:
                knowledge_repository.set_frame_enabled(session, vector_id, old_enabled)
            try:
                session.commit()
            except Exception:
                session.rollback()
            raise
    finally:
        session.close()


def set_knowledge_item_enabled(source_id: str, enabled: bool) -> None:
    """Backward-compatible job name for older queue payloads."""
    set_knowledge_source_enabled(source_id, enabled)


def delete_knowledge_source(source_id: str) -> None:
    """从检索层禁用素材，并在 PG 中保留 deleted 记录用于审计。"""
    settings = get_settings()
    session = next(get_db())
    try:
        source = knowledge_repository.get_by_source_id(session, source_id)
        if source is None:
            raise ValueError(f"unknown knowledge source: {source_id}")
        from app.services.milvus_service import MilvusService
        milvus = MilvusService(settings)
        frames = knowledge_repository.list_frames_by_source(session, source_id)
        for frame in frames:
            _set_vector_enabled(milvus, frame.vector_id, False)
            knowledge_repository.set_frame_enabled(session, frame.vector_id, False)
        source.desired_enabled = False
        knowledge_repository.update_source_status(session, source_id, "deleted")
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def process_knowledge_source(source_id: str) -> None:
    """Extract, embed and atomically upsert one knowledge source."""
    detach_stdin()
    settings = get_settings()
    # Keep worker dependency acquisition uniform; knowledge ingestion itself
    # does not use Redis for payloads or files.
    get_redis()
    written_vectors: list[int] = []
    session = next(get_db())
    milvus: Any = None
    try:
        source = knowledge_repository.get_by_source_id(session, source_id)
        if source is None:
            raise ValueError(f"unknown knowledge source: {source_id}")
        try:
            source_path = Path(source.file_path or "")
            if not source_path.is_file():
                raise FileNotFoundError(str(source_path))
            records: list[tuple[int, float, Path]] = []
            if source.source_type.lower() in {"image", "图片"}:
                records.append((0, 0.0, source_path))
            else:
                from app.services.frame_extraction_service import extract_frames
                from app.services.scene_detection_service import detect_keyframe_times
                from app.services.video_probe_service import probe_video, validate_video
                metadata = _retry(lambda: probe_video(source_path))
                _retry(lambda: validate_video(metadata, settings=settings))
                times = _retry(lambda: detect_keyframe_times(str(source_path), metadata.duration, settings))
                paths = _retry(lambda: extract_frames(str(source_path), times,
                                       settings.storage_data_dir + "/knowledge", settings))
                records = list(zip(range(len(paths)), times, paths))
            if not records:
                raise ValueError("knowledge source produced no frames")
            from app.services.clip_service import get_clip_service
            from app.services.milvus_service import MilvusService
            embeddings = _retry(lambda: get_clip_service().encode_images([path for _, _, path in records]))
            milvus = MilvusService(settings)
            for (frame_index, timestamp, path), embedding in zip(records, embeddings):
                vector_id = _stable_vector_id(source_id, frame_index)
                _retry(lambda: milvus.upsert_knowledge_frame({
                    "id": vector_id, "source_id": source_id, "source_type": source.source_type,
                    "frame_id": vector_id, "timestamp": timestamp, "label": source.label or "",
                    "reason": source.reason or "", "image_path": str(path),
                    "model_version": settings.clip_model_version, "enabled": False,
                    "embedding": embedding, "create_time": int(time.time()),
                }))
                written_vectors.append(vector_id)
                knowledge_repository.add_frame(session, source_id, frame_index, vector_id,
                    model_version=settings.clip_model_version, timestamp=timestamp,
                    image_path=str(path), enabled=False)
            # Phase 1: disabled vectors and disabled PG frames are durable first.
            session.commit()
            # Phase 2: enable Milvus, then commit the matching PG state explicitly.
            should_enable = bool(getattr(source, "desired_enabled", True))
            for vector_id in written_vectors:
                _set_vector_enabled(milvus, vector_id, should_enable)
            for frame in knowledge_repository.list_frames_by_source(session, source_id):
                knowledge_repository.set_frame_enabled(session, frame.vector_id, should_enable)
            knowledge_repository.update_source_status(session, source_id, "enabled" if should_enable else "disabled")
            try:
                session.commit()
            except Exception:
                session.rollback()
                for vector_id in written_vectors:
                    _set_vector_enabled(milvus, vector_id, False)
                failed = knowledge_repository.get_by_source_id(session, source_id)
                if failed is not None:
                    failed.status = "failed"
                session.commit()
                raise
        except Exception:
            session.rollback()
            failed = knowledge_repository.get_by_source_id(session, source_id)
            if failed is not None:
                failed.status = "failed"
            # Compensation is itself retried and is deliberately not swallowed.
            if written_vectors and milvus is not None:
                try:
                    from app.services.milvus_service import MilvusService
                    milvus = MilvusService(settings)
                    for vector_id in written_vectors:
                        _set_vector_enabled(milvus, vector_id, False)
                except Exception:
                    session.rollback()
                    raise
            session.commit()
            raise
    finally:
        session.close()
