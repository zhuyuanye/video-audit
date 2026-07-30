from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from app.api import knowledge
from app.dependencies import get_db, get_redis
from app.main import app
from app.models import Base, KnowledgeFrame, KnowledgeSource
from app.utils.file_utils import init_data_dirs


def _client(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    settings = SimpleNamespace(storage_data_dir=str(tmp_path), video_max_file_size_mb=1,
                               allowed_risk_labels=frozenset({"夸大宣传", "正常"}))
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
    assert client.post("/api/v1/knowledge/images?label=夸大宣传",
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


def test_knowledge_filters_form_fields_and_delete(tmp_path):
    client, Session, calls = _client(tmp_path)
    upload = client.post(
        "/api/v1/knowledge/images",
        data={"label": "夸大宣传", "reason": "样本", "external_source_id": "biz-source", "enabled": "false"},
        files={"file": ("x.jpg", b"image", "image/jpeg")},
    )
    assert upload.status_code == 202
    with Session() as session:
        source = session.query(KnowledgeSource).one()
        assert source.external_source_id == "biz-source"
        assert source.desired_enabled is False
        source.status = "enabled"
        session.add(KnowledgeFrame(source_id=source.source_id, frame_index=0, vector_id=1, model_version="ViT-B-32/openai", enabled=True))
        session.commit()
        source_id = source.source_id
    page = client.get("/api/v1/knowledge/items?label=夸大宣传&source_type=image&source_id=biz-source").json()
    assert page["total"] == 1
    assert page["items"][0]["external_source_id"] == "biz-source"
    delete = client.delete(f"/api/v1/knowledge/items/{source_id}")
    assert delete.status_code == 200
    assert calls[-1][1:] == (source_id, "delete")
    assert client.get("/api/v1/knowledge/items").json()["total"] == 0
    assert client.get("/api/v1/knowledge/items?status=deleted").json()["total"] == 1
    app.dependency_overrides.clear()
