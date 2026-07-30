"""RQ worker for the isolated Qwen queue."""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.models.audit_task import TaskStatus
from app.models.qwen_call_log import QwenCallLog
from app.repositories import ad_repository, audio_repository, result_repository, task_repository, video_repository
from app.services.decision_service import ManualReviewDecision, decide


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


def _result_fields(result: Any) -> dict[str, Any]:
    return {
        "risk": bool(getattr(result, "risk", True)),
        "label": getattr(result, "label", None),
        "reason": getattr(result, "reason", "Qwen 复核"),
        "confidence": getattr(result, "confidence", None),
        "evidence": getattr(result, "evidence", []),
        "need_human_review": bool(getattr(result, "need_human_review", False)),
    }


def _write_failure(session: Any, task: Any, reason: str) -> None:
    existing = result_repository.get_by_video_id(session, task.video_id)
    result_repository.create_manual_review(session, task.video_id, task_id=task.task_id,
                                           reason=reason)
    result_repository.upsert_result(
        session, task.video_id, task_id=task.task_id, risk=True,
        label=existing.candidate_label if existing else None, reason=reason,
        confidence=existing.confidence if existing else None,
        decision_source="manual_review", need_human_review=True,
        total_frame_count=existing.total_frame_count if existing else None,
        hit_frame_count=existing.hit_frame_count if existing else None,
        max_similarity=existing.max_similarity if existing else None,
        candidate_label=existing.candidate_label if existing else None,
        evidence_frames=existing.evidence_frames if existing else None,
        similar_cases=existing.similar_cases if existing else None,
    )
    task_repository.update_status(session, task.task_id, TaskStatus.manual_review,
                                  current_step="reviewing", error_message=reason)


def _ad_context(video: Any | None, ad_result: Any | None) -> dict[str, Any]:
    context: dict[str, Any] = {}
    if video is not None:
        for key in (
            "advertiser_id",
            "product_name",
            "industry_category",
            "landing_page_url",
            "target_audience",
            "ad_title",
            "qualification_status",
            "pre_review_status",
        ):
            value = getattr(video, key, None)
            if value:
                context[key] = value
    if ad_result is not None:
        context["ad_rule_result"] = {
            "status": getattr(ad_result, "status", None),
            "risk": getattr(ad_result, "risk", None),
            "risk_level": getattr(ad_result, "risk_level", None),
            "label": getattr(ad_result, "label", None),
            "reason": getattr(ad_result, "reason", None),
            "missing_materials": getattr(ad_result, "missing_materials", None),
            "reject_reasons": getattr(ad_result, "reject_reasons", None),
            "issues": getattr(ad_result, "issues", None),
        }
    return context


def process_qwen_review(task_id: str) -> None:
    """Read persisted evidence and perform only the Qwen-side decision."""
    settings = get_settings()
    redis_client = get_redis()  # explicitly inject the cross-worker semaphore client
    with _session() as session:
        task = task_repository.get_by_task_id(session, task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id}")
        manual = result_repository.get_manual_review_by_video(session, task.video_id)
        if manual is not None and manual.status == "completed":
            stored = result_repository.get_by_video_id(session, task.video_id)
            manual_decision = ManualReviewDecision(
                reviewed_risk=manual.reviewed_risk, label=manual.reviewed_label,
                reason=manual.reviewed_note or manual.reason or "人工复核", status=manual.status)
            decision = decide(manual_review=manual_decision,
                              valid_frame_count=(stored.total_frame_count or 0) if stored else 0,
                              evidence_frames=stored.evidence_frames if stored else [],
                              similar_cases=stored.similar_cases if stored else [])
            result_repository.upsert_result(session, task.video_id, task_id=task.task_id,
                risk=decision.risk, label=decision.label, reason=decision.reason,
                confidence=None, decision_source=decision.decision_source,
                need_human_review=False, total_frame_count=stored.total_frame_count if stored else None,
                hit_frame_count=stored.hit_frame_count if stored else None,
                max_similarity=stored.max_similarity if stored else None,
                candidate_label=stored.candidate_label if stored else None,
                evidence_frames=decision.evidence_frames, similar_cases=decision.similar_cases)
            task_repository.update_status(session, task.task_id, TaskStatus.completed,
                                          current_step="completed", error_message=None)
            session.commit()
            return
        claim = task_repository.start_step(session, task_id, "qwen_review")
        if not claim.claimed:
            session.commit()
            return
        stored = result_repository.get_by_video_id(session, task.video_id)
        if stored is None:
            task_repository.fail_step(session, task_id, "qwen_review", detail={"error": "missing result"})
            _write_failure(session, task, "缺少待复核结果")
            return
        evidence = stored.evidence_frames or []
        paths: list[str] = []
        for item in evidence:
            if not isinstance(item, dict):
                continue
            path = item.get("file_path", item.get("image_path"))
            if isinstance(path, str):
                paths.append(path)
        if not paths and not (manual is not None and manual.status == "completed"):
            task_repository.fail_step(session, task_id, "qwen_review", detail={"error": "missing evidence"})
            _write_failure(session, task, "缺少有效证据帧")
            return
        try:
            from app.services.qwen_service import QwenReviewFailed, QwenService
            service = QwenService(redis_client=redis_client, settings=settings)
            audio_result = audio_repository.get_by_video_id(session, task.video_id)
            ad_result = ad_repository.get_by_video_id(session, task.video_id)
            video = video_repository.get_by_video_id(session, task.video_id)
            reviewed = service.review(paths[: settings.qwen_maximum_images],
                                      candidate_label=stored.candidate_label,
                                      similar_cases=stored.similar_cases or [],
                                      ad_context=_ad_context(video, ad_result),
                                      audio_transcript=getattr(audio_result, "transcript", None))
            fields = _result_fields(reviewed)
            decision = decide(qwen_result=reviewed,
                              ad_result=ad_result,
                              audio_result=audio_result,
                              audio_failed=bool(audio_result is not None and audio_result.status == "failed"),
                              audio_required=getattr(settings, "audio_required", False),
                              is_high_confidence=not fields["need_human_review"],
                              valid_frame_count=len(paths),
                              # Qwen's evidence field is explanatory text/IDs;
                              # the durable image DTOs remain the source of truth.
                              evidence_frames=stored.evidence_frames or [],
                              similar_cases=stored.similar_cases or [])
            session.add(QwenCallLog(request_id=uuid.uuid4().hex, task_id=task.task_id,
                                    video_id=task.video_id, model=settings.qwen_model,
                                    prompt_version=getattr(settings, "qwen_prompt_version", "risk-review-v1"),
                                    image_count=len(paths[: settings.qwen_maximum_images]),
                                    status="succeeded", retry_count=0))
            result_repository.upsert_result(session, task.video_id, task_id=task.task_id,
                risk=decision.risk, label=decision.label, reason=decision.reason,
                confidence=decision.confidence, decision_source=decision.decision_source,
                need_human_review=decision.need_human_review,
                total_frame_count=stored.total_frame_count, hit_frame_count=stored.hit_frame_count,
                max_similarity=stored.max_similarity, candidate_label=stored.candidate_label,
                evidence_frames=decision.evidence_frames, similar_cases=decision.similar_cases)
            auto_knowledge_source_ids: tuple[str, ...] = ()
            try:
                from app.services.auto_knowledge_service import should_auto_ingest, stage_evidence_for_auto_knowledge
                if should_auto_ingest(
                    risk=decision.risk,
                    label=decision.label,
                    confidence=decision.confidence,
                    need_human_review=decision.need_human_review,
                    manual_confirmed=False,
                    settings=settings,
                ):
                    plan = stage_evidence_for_auto_knowledge(
                        session,
                        settings=settings,
                        video_id=task.video_id,
                        evidence_frames=decision.evidence_frames,
                        label=decision.label or "",
                        reason=decision.reason,
                        origin="qwen_vl",
                    )
                    auto_knowledge_source_ids = plan.source_ids
            except Exception:
                auto_knowledge_source_ids = ()
            if decision.need_human_review:
                task_repository.complete_step(session, task_id, "qwen_review")
                task_repository.fail_step(session, task_id, "reviewing", detail={"error": "manual review required"})
                _write_failure(session, task, decision.reason)
            else:
                task_repository.complete_step(session, task_id, "qwen_review")
                task_repository.complete_step(session, task_id, "reviewing")
                task_repository.update_status(session, task.task_id, TaskStatus.completed,
                                              current_step="completed", error_message=None)
            if auto_knowledge_source_ids:
                session.commit()
                try:
                    from app.services.auto_knowledge_service import enqueue_auto_knowledge
                    enqueue_auto_knowledge(redis_client, auto_knowledge_source_ids)
                except Exception:
                    pass
        except Exception as exc:
            # Do not persist exception text or request payload: it can contain
            # provider details.  Qwen failures are always manual review.
            session.rollback()
            task_repository.fail_step(session, task_id, "qwen_review", detail={"error": "Qwen failed"})
            task_repository.fail_step(session, task_id, "reviewing", detail={"error": "Qwen failed"})
            session.add(QwenCallLog(request_id=uuid.uuid4().hex, task_id=task.task_id,
                                    video_id=task.video_id, model=settings.qwen_model,
                                    prompt_version=getattr(settings, "qwen_prompt_version", "risk-review-v1"),
                                    image_count=len(paths), status="failed", retry_count=settings.qwen_maximum_retries,
                                    raw_error="Qwen review failed"))
            _write_failure(session, task, "Qwen 复核失败")
            session.commit()


def enqueue_qwen_review(redis_client: Any, task_id: str) -> Any:
    from rq import Queue
    return Queue("qwen_queue", connection=redis_client).enqueue(process_qwen_review, task_id)
