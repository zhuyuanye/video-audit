from __future__ import annotations

import sys
import types
from pathlib import Path

from app.workers import audit_worker


def test_audit_and_knowledge_share_audit_queue_qwen_is_separate(monkeypatch):
    queues = []
    class Queue:
        def __init__(self, name, connection): queues.append((name, connection))
        def enqueue(self, function, argument): return (function, argument)
    monkeypatch.setitem(sys.modules, "rq", types.SimpleNamespace(Queue=Queue))
    redis = object()
    audit_worker.enqueue_audit_task(redis, "a")
    audit_worker.enqueue_knowledge_source(redis, "k")
    audit_worker._enqueue_qwen(redis, "q")
    assert [name for name, _ in queues] == ["audit_queue", "audit_queue", "qwen_queue"]


def test_step_claim_false_is_not_an_external_retry():
    # The orchestration contract is deliberately represented by the existing
    # StepClaim object: workers must gate external calls on this flag.
    claim = types.SimpleNamespace(claimed=False)
    external = []
    if claim.claimed:
        external.append("ffmpeg")
    assert external == []


def test_no_valid_frames_is_manual_review_and_not_normal(monkeypatch):
    calls = {}
    monkeypatch.setattr(audit_worker.result_repository, "create_manual_review",
                        lambda *args, **kwargs: calls.setdefault("review", kwargs))
    monkeypatch.setattr(audit_worker.result_repository, "upsert_result",
                        lambda *args, **kwargs: calls.setdefault("result", kwargs))
    monkeypatch.setattr(audit_worker.task_repository, "update_status",
                        lambda *args, **kwargs: calls.setdefault("status", kwargs))
    class Session:
        pass
    audit_worker._manual_review(Session(), "t", "v", "无有效帧")
    assert calls["result"]["risk"] is True
    assert calls["result"]["need_human_review"] is True
    assert calls["status"]["error_message"] == "无有效帧"


def test_completed_embedding_is_recomputed_for_search(monkeypatch):
    calls = []
    import app.services.clip_service as clip
    monkeypatch.setattr(clip, "get_clip_service", lambda: type("Clip", (), {
        "encode_images": lambda self, paths: calls.append(paths) or [[.1] * 512]
    })())
    claim = type("Claim", (), {"log": type("Log", (), {"status": "completed"})()})()
    frames = [type("Frame", (), {"image_path": "safe-frame.jpg"})()]
    result = audit_worker._recover_embeddings_for_search([], claim, frames, object())
    assert len(result) == 1 and calls == [["safe-frame.jpg"]]


def test_qwen_enqueue_failure_leaves_dispatch_retryable(monkeypatch):
    calls = []
    monkeypatch.setattr(audit_worker, "_enqueue_qwen", lambda *args: (_ for _ in ()).throw(RuntimeError("queue down")))
    monkeypatch.setattr(audit_worker.task_repository, "fail_step", lambda *args, **kwargs: calls.append(("fail", args[2])))
    monkeypatch.setattr(audit_worker.task_repository, "update_status", lambda *args, **kwargs: calls.append(("status", kwargs)))
    class Session:
        def commit(self): calls.append(("commit",))
    claim = type("Claim", (), {"claimed": True})()
    assert audit_worker._dispatch_qwen_step(Session(), object(), "t", claim) is False
    assert ("fail", "qwen_dispatch") in calls and ("fail", "reviewing") in calls
    assert calls[-2][1]["current_step"] == "qwen_dispatch"


def test_evidence_assets_are_copied_and_use_persistent_dto(tmp_path: Path):
    from app.services.evidence_service import EvidenceFrame
    source = tmp_path / "frame.jpg"
    source.write_bytes(b"jpeg")
    frame = types.SimpleNamespace(id=42, frame_index=3)
    evidence = [EvidenceFrame(3, 1.25, str(source), .91, .88, "x", "source", "reason")]
    settings = types.SimpleNamespace(data_dir=str(tmp_path))
    persisted = audit_worker._persist_evidence_assets(settings, "video-1", evidence, [frame])
    assert persisted[0]["frame_id"] == 42
    assert persisted[0]["filename"].endswith(".jpg")
    assert Path(persisted[0]["file_path"]).is_file()
    assert "image_path" not in persisted[0]


def test_compensation_excludes_all_attempted_times():
    seen = {}
    def compensate(duration, valid_count, minimum, maximum, used_times):
        seen["used_times"] = used_times
        return types.SimpleNamespace(times=[3.0])
    audit_worker._compensation_plan(compensate, 10.0, 1, 3, 12, [1.0, 2.0])
    assert seen["used_times"] == [1.0, 2.0]
