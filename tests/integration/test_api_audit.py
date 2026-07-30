from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from app.dependencies import get_db, get_redis
from app.main import app
from app.models import AuditTask, AuditVideo, Base, TaskStepLog
from app.api import audit


def _client(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    calls = []
    settings = SimpleNamespace(storage_data_dir=str(tmp_path), video_max_file_size_mb=1)
    audit.get_settings = lambda: settings
    audit._enqueue = lambda *args: calls.append(args)
    app.dependency_overrides[get_db] = lambda: (yield from ())
    def db():
        session = Session()
        try:
            yield session
        finally:
            session.close()
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_redis] = lambda: object()
    from app.utils.file_utils import init_data_dirs
    init_data_dirs(str(tmp_path))
    return TestClient(app), Session, calls


def test_upload_commits_then_enqueues_without_audit_service(tmp_path):
    client, Session, calls = _client(tmp_path)
    response = client.post(
        "/api/v1/audit/videos",
        data={
            "external_video_id": "biz-1",
            "callback_url": "https://callback.example/audit",
            "force_qwen_review": "true",
            "advertiser_id": "adv-1",
            "product_name": "品牌食品",
            "industry_category": "食品",
            "landing_page_url": "https://landing.example/food",
            "target_audience": "成人",
            "ad_title": "夏季新品推广",
            "qualification_status": "provided",
            "pre_review_status": "not_required",
        },
        files={"file": ("clip.mp4", b"video bytes", "video/mp4")},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending"
    assert calls and calls[0][1:4] == ("audit_queue", "app.workers.audit_worker", "process_audit_task")
    with Session() as session:
        task = session.query(AuditTask).one()
        video = session.query(AuditVideo).one()
        assert task.force_qwen_review is True
        assert video.external_video_id == "biz-1"
        assert video.callback_url == "https://callback.example/audit"
        assert video.advertiser_id == "adv-1"
        assert video.product_name == "品牌食品"
        assert video.landing_page_url == "https://landing.example/food"
        media = client.get(f"/api/v1/audit/videos/{video.video_id}/media")
        assert media.status_code == 200


def test_upload_rejects_extension_and_cleans_oversize(tmp_path):
    client, _, _ = _client(tmp_path)
    assert client.post("/api/v1/audit/videos", files={"file": ("x.txt", b"x", "text/plain")}).status_code == 415
    response = client.post("/api/v1/audit/videos", files={"file": ("x.mp4", b"x" * (1024 * 1024 + 1), "video/mp4")})
    assert response.status_code == 413
    assert not list((tmp_path / "uploads").iterdir())


def test_retry_routes_qwen_and_audit_separately(tmp_path):
    client, Session, calls = _client(tmp_path)
    with Session() as session:
        for task_id, step in (("q", "qwen_review"), ("x", "audio_review"), ("a", "extracting")):
            video_id = task_id * 32
            session.add(AuditVideo(video_id=video_id, stored_path="/tmp/x", status="failed"))
            session.add(AuditTask(task_id=task_id, video_id=video_id, status="failed", current_step=step))
        session.commit()
    assert client.post("/api/v1/audit/tasks/q/retry").status_code == 200
    assert client.post("/api/v1/audit/tasks/x/retry").status_code == 200
    assert client.post("/api/v1/audit/tasks/a/retry").status_code == 200
    assert calls[-3][1] == "qwen_queue"
    assert calls[-2][1] == "audio_queue"
    assert calls[-1][1] == "audit_queue"
    app.dependency_overrides.clear()


def test_retry_specific_step_resets_downstream_logs(tmp_path):
    client, Session, calls = _client(tmp_path)
    with Session() as session:
        video_id = "b" * 32
        session.add(AuditVideo(video_id=video_id, stored_path="/tmp/x", status="failed"))
        session.add(AuditTask(task_id="task-step", video_id=video_id, status="failed", current_step="searching"))
        session.add(TaskStepLog(task_id="task-step", step="probing", status="completed"))
        session.add(TaskStepLog(task_id="task-step", step="searching", status="completed"))
        session.add(TaskStepLog(task_id="task-step", step="aggregating", status="completed"))
        session.commit()
    response = client.post("/api/v1/audit/tasks/task-step/steps/searching/retry")
    assert response.status_code == 200
    assert calls[-1][1] == "audit_queue"
    with Session() as session:
        task = session.query(AuditTask).filter_by(task_id="task-step").one()
        logs = {log.step: log.status for log in session.query(TaskStepLog).all()}
        assert task.current_step == "searching"
        assert task.retry_count == 1
        assert logs["probing"] == "completed"
        assert logs["searching"] == "failed"
        assert logs["aggregating"] == "failed"
    app.dependency_overrides.clear()
