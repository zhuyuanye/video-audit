"""RQ audit pipeline orchestration.

Only orchestration lives here.  Heavy media/CLIP/Milvus services are imported
inside their claimed step so an RQ worker can start without loading them.
"""
from __future__ import annotations

import time
import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.audit_task import TaskStatus
from app.repositories import ad_repository, audio_repository, frame_repository, result_repository, task_repository, video_repository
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


def _retry(call: Any, attempts: int) -> Any:
    last: Exception | None = None
    for number in range(attempts):
        try:
            return call()
        except Exception as exc:  # bounded, explicit service retry
            last = exc
            if number + 1 < attempts:
                time.sleep(2**number)
    assert last is not None
    raise last


def _finish_step(session: Any, task_id: str, step: str) -> None:
    task_repository.complete_step(session, task_id, step)
    session.commit()


def _manual_review(session: Any, task_id: str, video_id: str, reason: str) -> None:
    result_repository.create_manual_review(session, video_id, task_id=task_id, reason=reason)
    result_repository.upsert_result(session, video_id, task_id=task_id, risk=True,
                                     reason=reason, decision_source="manual_review",
                                     need_human_review=True)
    task_repository.update_status(session, task_id, TaskStatus.manual_review,
                                  current_step="reviewing", error_message=reason)


def _enqueue_qwen(redis_client: Any, task_id: str) -> None:
    from rq import Queue
    from app.workers.qwen_worker import process_qwen_review
    Queue("qwen_queue", connection=redis_client).enqueue(process_qwen_review, task_id)


def _enqueue_audio(redis_client: Any, task_id: str) -> None:
    from rq import Queue
    from app.workers.audio_worker import process_audio_review
    Queue("audio_queue", connection=redis_client).enqueue(process_audio_review, task_id)


def _step_terminal(session: Any, task_id: str, step: str) -> bool:
    log = task_repository.get_step_log(session, task_id, step)
    return log is not None and log.status in {"completed", "skipped"}


def _similar_cases(frame_hits: dict[int, list[Any]]) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for hits in frame_hits.values():
        for hit in hits:
            key = (hit.id, hit.source_id, hit.label, hit.reason)
            if key in seen:
                continue
            seen.add(key)
            cases.append({"id": hit.id, "source_id": hit.source_id,
                          "label": hit.label, "reason": hit.reason,
                          "similarity": hit.similarity})
    return cases


def _persist_evidence_assets(settings: Any, video_id: str, evidence: list[Any],
                             frames: list[Any]) -> list[dict[str, Any]]:
    """Copy selected JPEGs to durable evidence storage and return its DTO."""
    frame_by_index = {frame.frame_index: frame for frame in frames}
    directory = Path(settings.data_dir) / "evidence" / video_id
    directory.mkdir(parents=True, exist_ok=True)
    persisted: list[dict[str, Any]] = []
    for item in evidence:
        frame = frame_by_index.get(item.frame_index)
        if frame is None:
            continue
        filename = f"{uuid.uuid4().hex}.jpg"
        destination = directory / filename
        shutil.copy2(item.image_path, destination)
        persisted.append({"frame_id": frame.id, "frame_index": item.frame_index,
                          "timestamp": item.timestamp, "similarity": item.similarity,
                          "filename": filename, "file_path": str(destination)})
    return persisted


def _recover_embeddings_for_search(
    embeddings: list[list[float]], embedding_claim: Any, frames: list[Any], settings: Any
) -> list[list[float]]:
    """Rebuild non-persisted embeddings only from a completed embedding step."""
    if embeddings or getattr(embedding_claim.log, "status", None) != "completed":
        return embeddings
    from app.services.clip_service import get_clip_service
    return _retry(lambda: get_clip_service().encode_images(
        [frame.image_path for frame in frames]), 2)


def _compensation_plan(compensate_frames: Any, duration: float, valid_count: int,
                       minimum_frames: int, maximum_frames: int,
                       attempted_times: list[float]) -> Any:
    """Pass every attempted timestamp, including rejected first-pass times."""
    return compensate_frames(duration, valid_count, minimum_frames, maximum_frames,
                             attempted_times)


def _dispatch_qwen_step(session: Any, redis_client: Any, task_id: str, claim: Any) -> bool:
    """Enqueue once; a failed dispatch remains retryable instead of completed."""
    if not claim.claimed:
        return False
    try:
        _enqueue_qwen(redis_client, task_id)
        task_repository.complete_step(session, task_id, "qwen_dispatch")
        session.commit()
        return True
    except Exception:
        task_repository.fail_step(session, task_id, "qwen_dispatch",
                                  detail={"error": "enqueue failed"})
        task_repository.fail_step(session, task_id, "reviewing",
                                  detail={"error": "enqueue failed"})
        task_repository.update_status(session, task_id, TaskStatus.failed,
                                      current_step="qwen_dispatch", error_message="Qwen enqueue failed")
        session.commit()
        return False


def _dispatch_audio_step(session: Any, redis_client: Any, task_id: str, claim: Any) -> bool:
    """Dispatch audio review exactly once; failed dispatch remains retryable."""
    if not claim.claimed:
        return False
    try:
        _enqueue_audio(redis_client, task_id)
        task_repository.complete_step(session, task_id, "audio_dispatch")
        session.commit()
        return True
    except Exception:
        task_repository.fail_step(session, task_id, "audio_dispatch",
                                  detail={"error": "enqueue failed"})
        task_repository.update_status(session, task_id, TaskStatus.failed,
                                      current_step="audio_dispatch", error_message="Audio enqueue failed")
        session.commit()
        return False


def enqueue_audit_task(redis_client: Any, task_id: str) -> Any:
    from rq import Queue
    return Queue("audit_queue", connection=redis_client).enqueue(process_audit_task, task_id)


def enqueue_knowledge_source(redis_client: Any, source_id: str) -> Any:
    from rq import Queue
    from app.workers.knowledge_worker import process_knowledge_source
    return Queue("audit_queue", connection=redis_client).enqueue(process_knowledge_source, source_id)


def process_audit_task(task_id: str) -> None:
    """Run probing through decision, never calling Qwen in this worker."""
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
        try:
            # probing
            claim = task_repository.start_step(session, task_id, "probing")
            if claim.claimed:
                task_repository.update_status(session, task_id, TaskStatus.probing, current_step="probing")
                from app.services.video_probe_service import probe_video, validate_video
                metadata = _retry(lambda: probe_video(video.stored_path), 2)
                validate_video(metadata, settings=settings)
                video_repository.update_metadata(session, video.video_id, duration=metadata.duration,
                    width=metadata.width, height=metadata.height, codec=metadata.codec,
                    frame_rate=metadata.frame_rate, bit_rate=metadata.bit_rate,
                    has_audio=metadata.has_audio, file_size=metadata.file_size)
                _finish_step(session, task_id, "probing")

            # extracting and two-pass quality filtering
            claim = task_repository.start_step(session, task_id, "extracting")
            if claim.claimed:
                task_repository.update_status(session, task_id, TaskStatus.extracting, current_step="extracting")
                from app.services.scene_detection_service import detect_keyframe_times
                from app.services.frame_extraction_service import extract_frames
                from app.services.frame_quality_service import (assess_frame, compensate_frames,
                    insufficient_after_quality_filter, remove_invalid_frame)
                times = detect_keyframe_times(video.stored_path, float(video.duration or 0), settings)
                paths = _retry(lambda: extract_frames(video.stored_path, times,
                                                       settings.storage_data_dir + "/frames", settings), 2)
                valid = []
                used_times: list[float] = []
                attempted_times = list(times)
                accepted_phashes: list[str] = []
                for index, (path, timestamp) in enumerate(zip(paths, times)):
                    quality = assess_frame(path, accepted_phashes, settings=settings)
                    if not quality.valid:
                        remove_invalid_frame(path, quality)
                    frame = frame_repository.add_frame(session, video.video_id, index, timestamp, str(path),
                        width=quality.width, height=quality.height, blur_score=quality.blur_score,
                        phash=quality.phash, is_valid=quality.valid, filtered_reason=quality.reason)
                    if quality.valid:
                        valid.append(frame); used_times.append(timestamp)
                        if quality.phash:
                            accepted_phashes.append(quality.phash)
                if len(valid) < settings.frames_minimum_frames:
                    compensation = _compensation_plan(compensate_frames, float(video.duration or 0),
                        len(valid), settings.frames_minimum_frames, settings.frames_maximum_frames,
                        attempted_times)
                    extra_paths = _retry(lambda: extract_frames(video.stored_path, compensation.times,
                        settings.storage_data_dir + "/frames", settings), 2)
                    attempted_times.extend(compensation.times)
                    for offset, (path, timestamp) in enumerate(zip(extra_paths, compensation.times), start=len(paths)):
                        quality = assess_frame(path, accepted_phashes, settings=settings)
                        if not quality.valid:
                            remove_invalid_frame(path, quality)
                        frame = frame_repository.add_frame(session, video.video_id, offset, timestamp, str(path),
                            width=quality.width, height=quality.height, blur_score=quality.blur_score,
                            phash=quality.phash, is_valid=quality.valid, filtered_reason=quality.reason)
                        if quality.valid:
                            valid.append(frame)
                            if quality.phash:
                                accepted_phashes.append(quality.phash)
                if insufficient_after_quality_filter(len(valid), settings.frames_minimum_frames):
                    task_repository.fail_step(session, task_id, "extracting", detail={
                        "attempted_times": attempted_times, "valid_count": len(valid)})
                    _manual_review(session, task_id, video.video_id, "无有效帧")
                    return
                _finish_step(session, task_id, "extracting")
            frames = frame_repository.list_valid_frames_by_video(session, video.video_id)
            if not frames:
                _manual_review(session, task_id, video.video_id, "无有效帧")
                return

            # embedding
            claim = task_repository.start_step(session, task_id, "embedding")
            embedding_claim = claim
            embeddings: list[list[float]] = []
            if claim.claimed:
                task_repository.update_status(session, task_id, TaskStatus.embedding, current_step="embedding")
                from app.services.clip_service import get_clip_service
                embeddings = _retry(lambda: get_clip_service().encode_images([frame.image_path for frame in frames]), 2)
                _finish_step(session, task_id, "embedding")

            # searching
            claim = task_repository.start_step(session, task_id, "searching")
            from app.services.milvus_service import MilvusService, VectorHit
            frame_hits: dict[int, list[VectorHit]] = {}
            if claim.claimed:
                task_repository.update_status(session, task_id, TaskStatus.searching, current_step="searching")
                if not embeddings:
                    # Embeddings are intentionally not persisted as business
                    # data.  A completed embedding step may therefore be
                    # reconstructed from the durable frame paths when search
                    # is the step being retried.
                    embeddings = _recover_embeddings_for_search(embeddings, embedding_claim, frames, settings)
                if not embeddings:
                    raise RuntimeError("missing embeddings for claimed search step")
                hits = _retry(lambda: MilvusService(settings).search(embeddings), 3)
                for frame, hits_for_frame in zip(frames, hits):
                    frame_hits[frame.frame_index] = hits_for_frame
                    for hit in hits_for_frame:
                        frame_repository.add_hit(session, frame.id, hit.id, hit.similarity,
                            hit.source_id, hit.label, hit.reason, hit.image_path)
                _finish_step(session, task_id, "searching")
            else:
                for frame in frames:
                    stored = frame_repository.list_hits_by_frame(session, frame.id)
                    frame_hits[frame.frame_index] = [VectorHit(id=h.milvus_id, similarity=h.similarity,
                        label=h.label or "", source_id=h.source_id, reason=h.reason, image_path=h.image_path)
                        for h in stored if h.label]

            # aggregating
            claim = task_repository.start_step(session, task_id, "aggregating")
            from app.services.aggregation_service import aggregate_hits
            if claim.claimed:
                task_repository.update_status(session, task_id, TaskStatus.aggregating, current_step="aggregating")
            aggregate = aggregate_hits(frame_hits, total_frame_count=len(frames), settings=settings)
            candidate = aggregate.best_candidate
            _finish_step(session, task_id, "aggregating") if claim.claimed else None

            # Persist the complete review input before attempting any queue
            # side effect.  Dispatch has its own retryable step.
            input_claim = task_repository.start_step(session, task_id, "qwen_input")
            if not input_claim.claimed:
                stored_result = result_repository.get_by_video_id(session, video.video_id)
                if stored_result is None:
                    raise RuntimeError("missing persisted review input")
                persisted_evidence = stored_result.evidence_frames or []
                persisted_cases = stored_result.similar_cases or []
            else:
                from app.services.evidence_service import EvidenceInput, select_evidence
                from app.services.qwen_service import should_call_qwen
                candidate_label = candidate.label if candidate else None
                evidence_inputs = []
                for frame in frames:
                    hits_for_frame = frame_hits.get(frame.frame_index, [])
                    top = max(hits_for_frame, key=lambda h: h.similarity, default=None)
                    evidence_inputs.append(EvidenceInput(
                        frame_index=frame.frame_index, timestamp=frame.timestamp,
                        image_path=frame.image_path,
                        similarity=top.similarity if top else 0.0,
                        label=top.label if top else None, phash=frame.phash,
                        clarity=min(1.0, (frame.blur_score or settings.frames_blur_threshold) /
                                    settings.frames_blur_threshold), is_valid=True,
                    ))
                evidence = select_evidence(evidence_inputs, candidate_label,
                    settings.aggregation_maximum_evidence_frames)
                persisted_evidence = _persist_evidence_assets(settings, video.video_id, evidence, frames)
                persisted_cases = _similar_cases(frame_hits)
                # The preliminary result and its copied evidence are durable
                # before qwen_input is marked complete or dispatch is attempted.
                result_repository.upsert_result(session, video.video_id, task_id=task_id,
                    risk=bool(candidate), label=candidate.label if candidate else None,
                    reason="待复核" if candidate else "未发现风险候选",
                    confidence=candidate.score if candidate else 0.0,
                    decision_source="vector_rule" if candidate else "system_fallback",
                    need_human_review=bool(candidate), total_frame_count=len(frames),
                    hit_frame_count=candidate.hit_frame_count if candidate else 0,
                    max_similarity=candidate.max_similarity if candidate else None,
                    candidate_label=candidate.label if candidate else None,
                    evidence_frames=persisted_evidence, similar_cases=persisted_cases)
                session.commit()
                task_repository.complete_step(session, task_id, "qwen_input")
                session.commit()

            # audio review: extracted/transcribed in an isolated queue, then
            # this audit job is re-enqueued to continue the final decision.
            audio_needed = bool(video.has_audio and settings.audio_review_enabled)
            if not audio_needed:
                audio_claim = task_repository.start_step(
                    session, task_id, "audio_review", {"reason": "not required"}
                )
                if audio_claim.claimed:
                    task_repository.skip_step(session, task_id, "audio_review", {"reason": "not required"})
                    session.commit()
            elif not _step_terminal(session, task_id, "audio_review"):
                dispatch = task_repository.start_step(session, task_id, "audio_dispatch")
                if dispatch.claimed:
                    task_repository.update_status(
                        session, task_id, TaskStatus.audio_reviewing, current_step="audio_review"
                    )
                    if not _dispatch_audio_step(session, redis_client, task_id, dispatch):
                        return
                session.commit()
                return
            audio_result = audio_repository.get_by_video_id(session, video.video_id)
            audio_failed = bool(audio_result is not None and audio_result.status == "failed")

            # ad review consumes advertiser/product metadata and the optional
            # audio transcript before Qwen is considered.
            ad_result = ad_repository.get_by_video_id(session, video.video_id)
            if not settings.ad_review_enabled:
                ad_claim = task_repository.start_step(
                    session, task_id, "ad_review", {"reason": "disabled"}
                )
                if ad_claim.claimed:
                    ad_result = ad_repository.upsert_ad(
                        session,
                        video.video_id,
                        task_id=task_id,
                        status="disabled",
                        risk=None,
                        risk_level=None,
                        label=None,
                        reason="广告审核未启用",
                        confidence=None,
                        need_human_review=False,
                        missing_materials=[],
                        reject_reasons=[],
                        issues=[],
                    )
                    task_repository.skip_step(session, task_id, "ad_review", {"reason": "disabled"})
                    session.commit()
                else:
                    ad_result = None
            elif not _step_terminal(session, task_id, "ad_review"):
                ad_claim = task_repository.start_step(session, task_id, "ad_review")
                if ad_claim.claimed:
                    task_repository.update_status(session, task_id, TaskStatus.reviewing, current_step="ad_review")
                    from app.services.ad_review_service import AdReviewService
                    reviewed_ad = AdReviewService(settings).review(video, audio_result)
                    ad_result = ad_repository.upsert_ad(
                        session,
                        video.video_id,
                        task_id=task_id,
                        status=reviewed_ad.status,
                        risk=reviewed_ad.risk,
                        risk_level=reviewed_ad.risk_level,
                        label=reviewed_ad.label,
                        reason=reviewed_ad.reason,
                        confidence=reviewed_ad.confidence,
                        need_human_review=reviewed_ad.need_human_review,
                        missing_materials=reviewed_ad.missing_materials,
                        reject_reasons=reviewed_ad.reject_reasons,
                        issues=reviewed_ad.issues,
                    )
                    task_repository.complete_step(session, task_id, "ad_review")
                    session.commit()
                else:
                    session.commit()
                    return
            else:
                ad_result = ad_repository.get_by_video_id(session, video.video_id)

            # reviewing: this worker only decides whether to enqueue Qwen.
            claim = task_repository.start_step(session, task_id, "reviewing")
            if not claim.claimed:
                session.commit()
                return
            task_repository.update_status(session, task_id, TaskStatus.reviewing, current_step="reviewing")
            from app.services.qwen_service import should_call_qwen
            score = candidate.score if candidate else 0.0
            consistent = bool(candidate and candidate.hit_frame_count >= 2 and
                              candidate.top1_consistency >= 0.5)
            qwen_needed = (settings.qwen_enabled and should_call_qwen(
                score, consistent, bool(frames), settings.force_qwen_review or task.force_qwen_review,
                has_knowledge_hit=bool(candidate)))
            rule_candidate = candidate if candidate and score >= 0.75 else None
            dispatch = task_repository.start_step(session, task_id, "qwen_dispatch")
            ad_blocks_qwen = bool(
                ad_result is not None
                and (ad_result.need_human_review or ad_result.risk_level in {"reject", "manual_review"})
            )
            if qwen_needed and not ad_blocks_qwen:
                result_repository.upsert_result(session, video.video_id, task_id=task_id,
                    risk=True, label=candidate.label if candidate else None, reason="待 Qwen 复核",
                    confidence=score, decision_source="vector_rule", need_human_review=True,
                    total_frame_count=len(frames), hit_frame_count=candidate.hit_frame_count if candidate else 0,
                    max_similarity=candidate.max_similarity if candidate else None,
                    candidate_label=candidate.label if candidate else None,
                    evidence_frames=persisted_evidence, similar_cases=persisted_cases)
                if dispatch.claimed:
                    if not _dispatch_qwen_step(session, redis_client, task_id, dispatch):
                        return
                return
            if dispatch.claimed:
                reason = "ad_rule_blocked" if qwen_needed and ad_blocks_qwen else "not required"
                task_repository.skip_step(session, task_id, "qwen_dispatch", {"reason": reason})
            from app.services.decision_service import decide
            decision = decide(vector_rule=rule_candidate, valid_frame_count=len(frames),
                              ad_result=ad_result,
                              audio_result=audio_result, audio_failed=audio_failed,
                              audio_required=settings.audio_required,
                              evidence_frames=persisted_evidence, similar_cases=persisted_cases)
            result_repository.upsert_result(session, video.video_id, task_id=task_id,
                risk=decision.risk, label=decision.label, reason=decision.reason,
                confidence=decision.confidence, decision_source=decision.decision_source,
                need_human_review=decision.need_human_review, total_frame_count=len(frames),
                hit_frame_count=candidate.hit_frame_count if candidate else 0,
                max_similarity=candidate.max_similarity if candidate else None,
                candidate_label=candidate.label if candidate else None,
                evidence_frames=decision.evidence_frames, similar_cases=decision.similar_cases)
            if decision.need_human_review:
                result_repository.create_manual_review(
                    session,
                    video.video_id,
                    task_id=task_id,
                    reason=decision.reason,
                    status="pending",
                )
                task_repository.fail_step(
                    session,
                    task_id,
                    "reviewing",
                    detail={"error": "manual review required"},
                )
                task_repository.update_status(
                    session,
                    task_id,
                    TaskStatus.manual_review,
                    current_step="reviewing",
                    error_message=decision.reason,
                )
            else:
                task_repository.update_status(session, task_id, TaskStatus.completed, current_step="completed")
                task_repository.complete_step(session, task_id, "reviewing")
            session.commit()
        except Exception as exc:
            session.rollback()
            task_repository.update_status(session, task_id, TaskStatus.failed, error_message=str(exc)[:1000])
            session.commit()
            raise
