from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from app.api import audit
from app.dependencies import get_db
from app.main import app
from app.models import AuditResult, AuditVideo, Base
from app.utils.file_utils import init_data_dirs


def test_result_hides_internal_paths_and_evidence_rejects_traversal(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    video_id = "a" * 32
    filename = "b" * 32 + ".jpg"
    init_data_dirs(str(tmp_path))
    evidence_dir = tmp_path / "evidence" / video_id
    evidence_dir.mkdir()
    (evidence_dir / filename).write_bytes(b"jpeg")
    with Session() as session:
        session.add(AuditVideo(video_id=video_id, stored_path="/secret/video.mp4", status="completed"))
        session.add(AuditResult(video_id=video_id, risk=True, decision_source="rule",
                                need_human_review=False,
                                evidence_frames=[{"frame_id": 3, "timestamp": 1.2, "similarity": .9,
                                                   "filename": filename, "file_path": "/secret/frame.jpg",
                                                   "image_path": "/secret/image.jpg"}]))
        session.commit()
    audit.get_settings = lambda: SimpleNamespace(storage_data_dir=str(tmp_path))
    def db():
        session = Session()
        try:
            yield session
        finally:
            session.close()
    app.dependency_overrides[get_db] = db
    client = TestClient(app)
    response = client.get(f"/api/v1/audit/videos/{video_id}/result")
    assert response.status_code == 200
    text = response.text
    assert "file_path" not in text and "image_path" not in text and "/secret" not in text
    assert response.json()["evidence_frames"][0]["evidence_url"].endswith(filename)
    assert client.get(f"/api/v1/audit/videos/{video_id}/evidence/../secret.jpg").status_code in {404, 422}
    assert client.get(f"/api/v1/audit/videos/{video_id}/evidence/{filename}").status_code == 200
    app.dependency_overrides.clear()
