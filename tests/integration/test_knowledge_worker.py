from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import pytest

from app.workers import knowledge_worker


class Session:
    def __init__(self): self.commits = 0; self.rollbacks = 0
    def commit(self): self.commits += 1
    def rollback(self): self.rollbacks += 1
    def close(self): pass


def test_knowledge_failure_does_not_enable_source(monkeypatch, tmp_path: Path):
    session = Session()
    source = SimpleNamespace(source_id="s", file_path=str(tmp_path / "missing.jpg"), source_type="image",
                             status="processing", label="x", reason="r")
    monkeypatch.setattr(knowledge_worker, "get_db", lambda: iter((session,)))
    monkeypatch.setattr(knowledge_worker, "get_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "get_by_source_id", lambda *args: source)
    with pytest.raises(FileNotFoundError):
        knowledge_worker.process_knowledge_source("s")
    assert source.status == "failed"
    assert session.rollbacks == 1 and session.commits == 1
    # No frame/vector was written, so the failed source cannot be searchable.
    assert not hasattr(source, "enabled")


class CommitSession(Session):
    def __init__(self, fail_on=()):
        super().__init__()
        self.fail_on = set(fail_on)
    def commit(self):
        self.commits += 1
        if self.commits in self.fail_on:
            raise RuntimeError("PG commit failed")


class Milvus:
    def __init__(self, settings=None):
        self.settings = settings
        self.states = {}
        self.client = self
    def upsert_knowledge_frame(self, record):
        self.states[record["id"]] = record["enabled"]
    def disable_knowledge_frame(self, vector_id):
        self.states[vector_id] = False
    def upsert(self, **kwargs):
        for row in kwargs["data"]:
            self.states[row["id"]] = row["enabled"]


def _patch_ingestion(monkeypatch, session, source, frame, milvus):
    settings = SimpleNamespace(storage_data_dir="/tmp", clip_model_version="v",
                               milvus_collection="c")
    milvus.settings = settings
    monkeypatch.setattr(knowledge_worker, "get_db", lambda: iter((session,)))
    monkeypatch.setattr(knowledge_worker, "get_redis", lambda: object())
    monkeypatch.setattr(knowledge_worker, "get_settings", lambda: settings)
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "get_by_source_id", lambda *args: source)
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "add_frame", lambda *args, **kwargs: None)
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "list_frames_by_source", lambda *args: [frame])
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "set_frame_enabled",
                        lambda s, vector_id, enabled: setattr(frame, "enabled", enabled))
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "update_source_status",
                        lambda s, source_id, status: setattr(source, "status", status))
    import app.services.clip_service as clip
    monkeypatch.setattr(clip, "get_clip_service", lambda: SimpleNamespace(encode_images=lambda images: [[0.0] * 512]))
    import app.services.milvus_service as ms
    monkeypatch.setattr(ms, "MilvusService", lambda settings: milvus)
    return settings


def test_ingestion_final_pg_commit_failure_disables_batch(monkeypatch, tmp_path: Path):
    path = tmp_path / "source.jpg"
    path.write_bytes(b"image")
    session = CommitSession(fail_on={2})
    source = SimpleNamespace(source_id="s", file_path=str(path), source_type="image",
                             status="processing", label="夸大宣传", reason="r")
    frame = SimpleNamespace(vector_id=knowledge_worker._stable_vector_id("s", 0), enabled=False)
    milvus = Milvus()
    _patch_ingestion(monkeypatch, session, source, frame, milvus)
    with pytest.raises(RuntimeError, match="PG commit failed"):
        knowledge_worker.process_knowledge_source("s")
    assert milvus.states[frame.vector_id] is False
    assert source.status != "enabled"


def test_ingestion_normal_path_commits_enabled(monkeypatch, tmp_path: Path):
    path = tmp_path / "source.jpg"
    path.write_bytes(b"image")
    session = CommitSession()
    source = SimpleNamespace(source_id="s", file_path=str(path), source_type="image",
                             status="processing", label="夸大宣传", reason="r")
    frame = SimpleNamespace(vector_id=knowledge_worker._stable_vector_id("s", 0), enabled=False)
    milvus = Milvus()
    _patch_ingestion(monkeypatch, session, source, frame, milvus)
    knowledge_worker.process_knowledge_source("s")
    assert milvus.states[frame.vector_id] is True and source.status == "enabled" and frame.enabled is True


def test_toggle_commit_failure_restores_milvus_state(monkeypatch):
    session = CommitSession(fail_on={1})
    source = SimpleNamespace(source_id="s", status="disabled")
    frame = SimpleNamespace(vector_id=9, enabled=False)
    milvus = Milvus()
    milvus.states[9] = False
    settings = SimpleNamespace(clip_model_version="v", milvus_collection="c")
    milvus.settings = settings
    monkeypatch.setattr(knowledge_worker, "get_db", lambda: iter((session,)))
    monkeypatch.setattr(knowledge_worker, "get_settings", lambda: settings)
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "get_by_source_id", lambda *args: source)
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "list_frames_by_source", lambda *args: [frame])
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "set_frame_enabled",
                        lambda s, vector_id, enabled: setattr(frame, "enabled", enabled))
    monkeypatch.setattr(knowledge_worker.knowledge_repository, "update_source_status",
                        lambda s, source_id, status: setattr(source, "status", status))
    import app.services.milvus_service as ms
    monkeypatch.setattr(ms, "MilvusService", lambda settings: milvus)
    with pytest.raises(RuntimeError, match="PG commit failed"):
        knowledge_worker.set_knowledge_source_enabled("s", True)
    assert milvus.states[9] is False and source.status == "disabled" and frame.enabled is False
