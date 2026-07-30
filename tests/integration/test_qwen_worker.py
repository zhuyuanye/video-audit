from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

from app.workers import qwen_worker


class Session:
    def __init__(self): self.added = []; self.commits = 0
    def add(self, value): self.added.append(value)
    def commit(self): self.commits += 1
    def rollback(self): pass
    def close(self): pass


def test_qwen_worker_injects_redis_and_completes(monkeypatch):
    session = Session()
    redis = object()
    task = SimpleNamespace(task_id="t", video_id="v")
    durable_evidence = [{"frame_id": 42, "timestamp": 1.0, "similarity": .9,
                         "filename": "evidence.jpg", "file_path": "evidence.jpg"}]
    stored = SimpleNamespace(evidence_frames=durable_evidence, candidate_label="x",
                             similar_cases=[], total_frame_count=1, hit_frame_count=1,
                             max_similarity=.9)
    seen = {}
    @contextmanager
    def fake_session():
        yield session
        session.commit()
    monkeypatch.setattr(qwen_worker, "_session", fake_session)
    monkeypatch.setattr(qwen_worker, "get_redis", lambda: redis)
    monkeypatch.setattr(qwen_worker.task_repository, "get_by_task_id", lambda s, t: task)
    monkeypatch.setattr(qwen_worker.task_repository, "start_step",
                        lambda *args, **kwargs: type("Claim", (), {"claimed": True})())
    monkeypatch.setattr(qwen_worker.result_repository, "get_by_video_id", lambda s, v: stored)
    monkeypatch.setattr(qwen_worker.result_repository, "get_manual_review_by_video", lambda s, v: None)
    monkeypatch.setattr(qwen_worker.audio_repository, "get_by_video_id", lambda s, v: None)
    monkeypatch.setattr(qwen_worker.ad_repository, "get_by_video_id", lambda s, v: None)
    monkeypatch.setattr(qwen_worker.video_repository, "get_by_video_id", lambda s, v: None)
    upserted = {}
    monkeypatch.setattr(qwen_worker.result_repository, "upsert_result",
                        lambda *a, **kw: upserted.update(kw))
    monkeypatch.setattr(qwen_worker.task_repository, "update_status", lambda *a, **kw: None)
    monkeypatch.setattr(qwen_worker.task_repository, "complete_step", lambda *a, **kw: None)
    class Qwen:
        def __init__(self, **kwargs): seen["redis"] = kwargs["redis_client"]
        def review(self, *args, **kwargs):
            return SimpleNamespace(risk=True, label="x", reason="hit", confidence=.9,
                                   evidence=["qwen textual evidence"], need_human_review=False)
    monkeypatch.setattr(qwen_worker, "get_settings", lambda: SimpleNamespace(qwen_model="qwen",
        qwen_maximum_images=3))
    import app.services.qwen_service as service_module
    monkeypatch.setattr(service_module, "QwenService", Qwen)
    qwen_worker.process_qwen_review("t")
    assert seen["redis"] is redis
    assert session.commits == 1
    assert upserted["evidence_frames"] == durable_evidence


def test_qwen_worker_auto_ingests_high_confidence_risk(monkeypatch):
    session = Session()
    redis = object()
    task = SimpleNamespace(task_id="t", video_id="v")
    durable_evidence = [{"frame_id": 42, "frame_index": 0, "timestamp": 1.0,
                         "filename": "evidence.jpg", "file_path": "evidence.jpg"}]
    stored = SimpleNamespace(evidence_frames=durable_evidence, candidate_label=None,
                             similar_cases=[], total_frame_count=1, hit_frame_count=0,
                             max_similarity=None)
    calls = {}
    @contextmanager
    def fake_session():
        yield session
        session.commit()
    monkeypatch.setattr(qwen_worker, "_session", fake_session)
    monkeypatch.setattr(qwen_worker, "get_redis", lambda: redis)
    monkeypatch.setattr(qwen_worker.task_repository, "get_by_task_id", lambda s, t: task)
    monkeypatch.setattr(qwen_worker.task_repository, "start_step",
                        lambda *args, **kwargs: SimpleNamespace(claimed=True))
    monkeypatch.setattr(qwen_worker.result_repository, "get_by_video_id", lambda s, v: stored)
    monkeypatch.setattr(qwen_worker.result_repository, "get_manual_review_by_video", lambda s, v: None)
    monkeypatch.setattr(qwen_worker.audio_repository, "get_by_video_id", lambda s, v: None)
    monkeypatch.setattr(qwen_worker.ad_repository, "get_by_video_id", lambda s, v: None)
    monkeypatch.setattr(qwen_worker.video_repository, "get_by_video_id", lambda s, v: None)
    monkeypatch.setattr(qwen_worker.result_repository, "upsert_result", lambda *a, **kw: None)
    monkeypatch.setattr(qwen_worker.task_repository, "update_status", lambda *a, **kw: None)
    monkeypatch.setattr(qwen_worker.task_repository, "complete_step", lambda *a, **kw: None)
    class Qwen:
        def __init__(self, **kwargs): pass
        def review(self, *args, **kwargs):
            return SimpleNamespace(risk=True, label="夸大宣传", reason="命中",
                                   confidence=.91, evidence=[], need_human_review=False)
    monkeypatch.setattr(qwen_worker, "get_settings", lambda: SimpleNamespace(
        qwen_model="qwen", qwen_maximum_images=3, auto_knowledge_ingest_enabled=True,
        auto_knowledge_min_confidence=.85, auto_knowledge_require_manual_confirmation=False))
    import app.services.qwen_service as service_module
    import app.services.auto_knowledge_service as auto_module
    monkeypatch.setattr(service_module, "QwenService", Qwen)
    def stage(*args, **kwargs):
        calls["stage"] = kwargs
        return SimpleNamespace(source_ids=("source-1",))
    def enqueue(redis_client, source_ids):
        calls["enqueue"] = (redis_client, tuple(source_ids))
    monkeypatch.setattr(auto_module, "stage_evidence_for_auto_knowledge", stage)
    monkeypatch.setattr(auto_module, "enqueue_auto_knowledge", enqueue)
    qwen_worker.process_qwen_review("t")
    assert calls["stage"]["origin"] == "qwen_vl"
    assert calls["stage"]["label"] == "夸大宣传"
    assert calls["enqueue"] == (redis, ("source-1",))


def test_duplicate_qwen_job_does_not_call_external(monkeypatch):
    session = Session()
    task = SimpleNamespace(task_id="t", video_id="v")
    @contextmanager
    def fake_session():
        yield session
        session.commit()
    monkeypatch.setattr(qwen_worker, "_session", fake_session)
    monkeypatch.setattr(qwen_worker, "get_redis", lambda: object())
    monkeypatch.setattr(qwen_worker.task_repository, "get_by_task_id", lambda *args: task)
    monkeypatch.setattr(qwen_worker.result_repository, "get_manual_review_by_video", lambda *args: None)
    monkeypatch.setattr(qwen_worker.ad_repository, "get_by_video_id", lambda *args: None)
    monkeypatch.setattr(qwen_worker.video_repository, "get_by_video_id", lambda *args: None)
    monkeypatch.setattr(qwen_worker.task_repository, "start_step",
                        lambda *args, **kwargs: SimpleNamespace(claimed=False))
    monkeypatch.setattr(qwen_worker, "get_settings", lambda: SimpleNamespace())
    qwen_worker.process_qwen_review("t")


def test_completed_manual_normal_overrides_qwen(monkeypatch):
    session = Session()
    task = SimpleNamespace(task_id="t", video_id="v")
    stored = SimpleNamespace(evidence_frames=[{"image_path": "frame.jpg"}], candidate_label="x",
                             similar_cases=[], total_frame_count=1, hit_frame_count=1, max_similarity=.9)
    manual = SimpleNamespace(reviewed_risk=False, reviewed_label="正常", reviewed_note="无风险",
                              reason="人工结论", status="completed")
    captured = {}
    @contextmanager
    def fake_session():
        yield session
        session.commit()
    monkeypatch.setattr(qwen_worker, "_session", fake_session)
    monkeypatch.setattr(qwen_worker, "get_redis", lambda: object())
    monkeypatch.setattr(qwen_worker, "get_settings", lambda: SimpleNamespace(qwen_model="qwen", qwen_maximum_images=3))
    monkeypatch.setattr(qwen_worker.task_repository, "get_by_task_id", lambda *args: task)
    monkeypatch.setattr(qwen_worker.task_repository, "start_step", lambda *args, **kwargs: SimpleNamespace(claimed=True))
    monkeypatch.setattr(qwen_worker.task_repository, "complete_step", lambda *args, **kwargs: None)
    monkeypatch.setattr(qwen_worker.task_repository, "update_status", lambda *args, **kwargs: None)
    monkeypatch.setattr(qwen_worker.result_repository, "get_by_video_id", lambda *args: stored)
    monkeypatch.setattr(qwen_worker.result_repository, "get_manual_review_by_video", lambda *args: manual)
    monkeypatch.setattr(qwen_worker.result_repository, "upsert_result", lambda *args, **kwargs: captured.update(kwargs))
    monkeypatch.setattr(qwen_worker.ad_repository, "get_by_video_id", lambda *args: None)
    monkeypatch.setattr(qwen_worker.video_repository, "get_by_video_id", lambda *args: None)
    qwen_worker.process_qwen_review("t")
    assert captured["risk"] is False and captured["label"] == "正常"
    assert captured["need_human_review"] is False
