from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from app.config import Settings
from scripts import import_knowledge


class Session:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
    def commit(self): self.commits += 1
    def rollback(self): self.rollbacks += 1
    def close(self): pass


def test_import_defaults_to_safe_dry_run(tmp_path: Path):
    (tmp_path / "one.jpg").write_bytes(b"image")
    settings = Settings(_env_file=None)
    settings.storage_data_dir = str(tmp_path / "data")
    result = import_knowledge.import_directory(tmp_path, "夸大宣传", "test", settings=settings)
    assert result == {"count": 1, "enqueued": 0, "failed": 0, "dry_run": True}
    assert not (tmp_path / "data").exists()


def test_second_asset_failure_does_not_remove_first(monkeypatch, tmp_path: Path):
    (tmp_path / "a.jpg").write_bytes(b"a")
    (tmp_path / "b.jpg").write_bytes(b"b")
    settings = Settings(_env_file=None)
    settings.storage_data_dir = str(tmp_path / "data")
    session = Session()
    created = []
    monkeypatch.setattr(import_knowledge, "create_source", lambda *args, **kwargs: created.append(args[1]))
    monkeypatch.setattr("app.repositories.knowledge_repository.update_source_status",
                        lambda *args, **kwargs: None)
    class Queue:
        count = 0
        def __init__(self, name, connection): pass
        def enqueue(self, function, source_id):
            Queue.count += 1
            if Queue.count == 2:
                raise RuntimeError("queue unavailable")
    monkeypatch.setitem(sys.modules, "rq", types.SimpleNamespace(Queue=Queue))
    result = import_knowledge.import_directory(tmp_path, "夸大宣传", "test", dry_run=False,
        settings=settings, session=session, redis_client=object())
    assert result["enqueued"] == 1 and result["failed"] == 1
    assert (Path(settings.data_dir) / "knowledge" / created[0]).exists()
    assert session.commits >= 2 and session.rollbacks == 1


def test_import_rejects_normal_and_over_200mb(tmp_path: Path):
    path = tmp_path / "large.jpg"
    with path.open("wb") as stream:
        stream.truncate(import_knowledge.MAX_ASSET_BYTES + 1)
    settings = Settings(_env_file=None)
    settings.storage_data_dir = str(tmp_path / "data")
    with pytest.raises(ValueError):
        import_knowledge.import_directory(tmp_path, "正常", "bad", settings=settings)
    result = import_knowledge.import_directory(tmp_path, "夸大宣传", "large", dry_run=False,
        settings=settings, session=Session(), redis_client=object())
    assert result["failed"] == 1 and result["enqueued"] == 0
