from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from app.api import knowledge
from app.dependencies import get_db, get_redis
from app.main import app
from app.models import Base, KnowledgeSource
from app.utils.file_utils import init_data_dirs


def _client(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    settings = SimpleNamespace(storage_data_dir=str(tmp_path), video_max_file_size_mb=1,
                               allowed_risk_labels=frozenset({"赌博", "正常"}))
    knowledge.get_settings = lambda: settings
    calls = []
    knowledge._enqueue = lambda *args: calls.append(args)
    def db():
        session = Session()
        try:
            yield session
        finally:
            session.close()
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_redis] = lambda: object()
    init_data_dirs(str(tmp_path))
    return TestClient(app), Session, calls


def test_knowledge_upload_validates_label_and_size(tmp_path):
    client, _, _ = _client(tmp_path)
    assert client.post("/api/v1/knowledge/images?label=正常",
                       files={"file": ("x.jpg", b"x", "image/jpeg")}).status_code == 422
    assert client.post("/api/v1/knowledge/images?label=赌博",
                       files={"file": ("x.jpg", b"x" * (1024 * 1024 + 1), "image/jpeg")}).status_code == 413
    assert not list((tmp_path / "knowledge").iterdir())
    app.dependency_overrides.clear()


def test_patch_uses_source_id_and_enable_job(tmp_path):
    client, Session, calls = _client(tmp_path)
    with Session() as session:
        session.add(KnowledgeSource(source_id="source-1", source_type="image", status="disabled"))
        session.commit()
    response = client.patch("/api/v1/knowledge/items/source-1", json={"enabled": True})
    assert response.status_code == 200
    assert calls[-1][1:] == ("source-1", True)
    assert client.patch("/api/v1/knowledge/items/source-1", json={"enabled": True, "disabled": False}).status_code == 422
    app.dependency_overrides.clear()
