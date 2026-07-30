"""RQ worker for the isolated audio review queue."""
from __future__ import annotations

import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.audit_task import TaskStatus
from app.repositories import audio_repository, result_repository, task_repository, video_repository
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


def _enqueue_audit(redis_client: Any, task_id: str) -> None:
    from rq import Queue
    from app.workers.audit_worker import process_audit_task

    Queue("audit_queue", connection=redis_client).enqueue(process_audit_task, task_id)


def _manual_review(session: Any, task: Any, reason: str, label: str | None = None) -> None:
    existing = result_repository.get_by_video_id(session, task.video_id)
    result_repository.create_manual_review(session, task.video_id, task_id=task.task_id, reason=reason)
    result_repository.upsert_result(
        session,
        task.video_id,
        task_id=task.task_id,
        risk=True,
        label=label or (existing.candidate_label if existing else None),
        reason=reason,
        confidence=existing.confidence if existing else None,
        decision_source="manual_review",
        need_human_review=True,
        total_frame_count=existing.total_frame_count if existing else None,
        hit_frame_count=existing.hit_frame_count if existing else None,
        max_similarity=existing.max_similarity if existing else None,
        candidate_label=existing.candidate_label if existing else None,
        evidence_frames=existing.evidence_frames if existing else None,
        similar_cases=existing.similar_cases if existing else None,
    )
    task_repository.update_status(
        session,
        task.task_id,
        TaskStatus.manual_review,
        current_step="audio_review",
        error_message=reason,
    )


def _persist_skipped(session: Any, task: Any, reason: str, status: str = "skipped") -> None:
    settings = get_settings()
    audio_repository.upsert_audio(
        session,
        task.video_id,
        task_id=task.task_id,
        status=status,
        provider=settings.audio_asr_provider,
        model=settings.audio_asr_model,
        prompt_version=settings.audio_prompt_version,
        transcript="",
        risk=None,
        label=None,
        reason=reason,
        confidence=None,
        need_human_review=False,
        evidence_segments=[],
    )


def process_audio_review(task_id: str) -> None:
    """Extract audio, run ASR/text rules, then re-enqueue audit finalization."""
    detach_stdin()
    settings = get_settings()
    redis_client = get_redis()
    with _session() as session:
        task = task_repository.get_by_task_id(session, task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id}")
        video = video_repository.get_by_video_id(session, task.video_id)
        if video is None:
            raise ValueError(f"unknown video: {task.video_id}")
        claim = task_repository.start_step(session, task_id, "audio_review")
        if not claim.claimed:
            session.commit()
            return
        task_repository.update_status(
            session,
            task_id,
            TaskStatus.audio_reviewing,
            current_step="audio_review",
        )
        session.commit()
        if not settings.audio_review_enabled or not video.has_audio:
            _persist_skipped(session, task, "视频无音轨或音频审核未启用")
            task_repository.skip_step(session, task_id, "audio_review", {"reason": "not required"})
            session.commit()
            _enqueue_audit(redis_client, task_id)
            return
        if settings.audio_asr_provider == "disabled":
            reason = "音频 ASR 未启用"
            _persist_skipped(session, task, reason)
            if settings.audio_required:
                task_repository.fail_step(session, task_id, "audio_review", detail={"error": "ASR disabled"})
                _manual_review(session, task, reason)
            else:
                task_repository.skip_step(session, task_id, "audio_review", {"reason": reason})
                session.commit()
                _enqueue_audit(redis_client, task_id)
            return
        try:
            from app.services.audio_extraction_service import extract_audio_track
            from app.services.audio_review_service import AudioReviewService

            extracted = extract_audio_track(
                video.stored_path,
                Path(settings.storage_data_dir) / "audio",
                settings,
            )
            audio_repository.upsert_audio(
                session,
                video.video_id,
                task_id=task_id,
                audio_path=str(extracted.path),
                format=extracted.format,
                sample_rate=extracted.sample_rate,
                channels=extracted.channels,
                duration=extracted.duration,
                file_size=extracted.file_size,
                status="transcribing",
                provider=settings.audio_asr_provider,
                model=settings.audio_asr_model,
                prompt_version=settings.audio_prompt_version,
            )
            session.commit()
            service = AudioReviewService(settings=settings)
            started = time.monotonic()
            transcript = service.transcribe(extracted.path)
            latency_ms = int((time.monotonic() - started) * 1000)
            audio_repository.add_call_log(
                session,
                task_id=task_id,
                video_id=video.video_id,
                provider=settings.audio_asr_provider,
                model=settings.audio_asr_model,
                prompt_version=settings.audio_prompt_version,
                status="succeeded",
                latency_ms=latency_ms,
                retry_count=0,
            )
            reviewed = service.review_transcript(transcript)
            audio_repository.upsert_audio(
                session,
                video.video_id,
                task_id=task_id,
                audio_path=str(extracted.path),
                format=extracted.format,
                sample_rate=extracted.sample_rate,
                channels=extracted.channels,
                duration=extracted.duration,
                file_size=extracted.file_size,
                status="completed",
                provider=settings.audio_asr_provider,
                model=settings.audio_asr_model,
                prompt_version=settings.audio_prompt_version,
                transcript=reviewed.transcript[:12000],
                language=reviewed.language,
                asr_confidence=transcript.confidence,
                risk=reviewed.risk,
                label=reviewed.label,
                reason=reviewed.reason,
                confidence=reviewed.confidence,
                need_human_review=reviewed.need_human_review,
                evidence_segments=[item.model_dump(mode="json") for item in reviewed.evidence_segments],
                raw_metadata=transcript.raw_metadata,
            )
            if reviewed.need_human_review:
                task_repository.fail_step(session, task_id, "audio_review", detail={"error": "manual review required"})
                _manual_review(session, task, reviewed.reason, reviewed.label)
                return
            task_repository.complete_step(session, task_id, "audio_review")
            session.commit()
            _enqueue_audit(redis_client, task_id)
        except Exception:
            session.rollback()
            audio_repository.add_call_log(
                session,
                task_id=task_id,
                video_id=video.video_id,
                provider=settings.audio_asr_provider,
                model=settings.audio_asr_model,
                prompt_version=settings.audio_prompt_version,
                status="failed",
                retry_count=settings.audio_asr_maximum_retries,
                raw_error="audio review failed",
            )
            audio_repository.upsert_audio(
                session,
                video.video_id,
                task_id=task_id,
                status="failed",
                provider=settings.audio_asr_provider,
                model=settings.audio_asr_model,
                prompt_version=settings.audio_prompt_version,
                risk=None,
                label=None,
                reason="音频审核失败",
                confidence=None,
                need_human_review=settings.audio_required,
            )
            if settings.audio_required:
                task_repository.fail_step(session, task_id, "audio_review", detail={"error": "audio review failed"})
                _manual_review(session, task, "音频审核失败")
            else:
                task_repository.skip_step(session, task_id, "audio_review", {"error": "audio review failed"})
                session.commit()
                _enqueue_audit(redis_client, task_id)


def enqueue_audio_review(redis_client: Any, task_id: str) -> Any:
    from rq import Queue

    return Queue("audio_queue", connection=redis_client).enqueue(process_audio_review, task_id)
