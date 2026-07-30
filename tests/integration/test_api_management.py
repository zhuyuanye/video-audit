from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import manual_review, system
from app.dependencies import get_db, get_redis, get_settings_dep
from app.main import app
from app.models import (
    AuditAd,
    AuditFrame,
    AuditHit,
    AuditAudio,
    AuditResult,
    AuditTask,
    AuditVideo,
    Base,
    KnowledgeFrame,
    KnowledgeSource,
    ManualReview,
    QwenCallLog,
    TaskStepLog,
)


def _client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_redis] = lambda: object()
    return TestClient(app), Session


def test_management_endpoints_return_frontend_contract():
    client, Session = _client()
    video_id = "a" * 32
    evidence_filename = "b" * 32 + ".jpg"
    with Session() as session:
        video = AuditVideo(
            video_id=video_id,
            original_filename="clip.mp4",
            stored_path="/tmp/clip.mp4",
            file_size=2 * 1024 * 1024,
            duration=12.5,
            width=1280,
            height=720,
            codec="H.264",
            frame_rate=25,
            has_audio=True,
            advertiser_id="adv-1",
            product_name="收益课",
            industry_category="教育培训",
            landing_page_url="https://landing.example/ad",
            target_audience="成人",
            ad_title="7 天稳定收益",
            qualification_status="provided",
            pre_review_status="not_required",
            status="manual_review",
        )
        task = AuditTask(
            task_id="task-1",
            video_id=video_id,
            status="manual_review",
            progress=85,
            current_step="reviewing",
            started_at=datetime(2026, 7, 29, 10, 0, 0),
            finished_at=datetime(2026, 7, 29, 10, 0, 10),
        )
        session.add_all([video, task])
        session.flush()
        frame = AuditFrame(
            video_id=video_id,
            frame_index=0,
            timestamp=1.2,
            image_path="/tmp/frame.jpg",
            blur_score=82,
        )
        session.add(frame)
        session.flush()
        session.add(
            AuditHit(
                frame_id=frame.id,
                milvus_id=9001,
                source_id="risk-1",
                label="夸大宣传",
                reason="相似案例",
                similarity=0.92,
            )
        )
        session.add(
            AuditResult(
                video_id=video_id,
                task_id="task-1",
                risk=True,
                label="夸大宣传",
                reason="待人工确认",
                confidence=0.92,
                decision_source="vector_rule",
                need_human_review=True,
                total_frame_count=1,
                hit_frame_count=1,
                max_similarity=0.92,
                candidate_label="夸大宣传",
                evidence_frames=[
                    {
                        "frame_id": frame.id,
                        "frame_index": frame.frame_index,
                        "timestamp": frame.timestamp,
                        "similarity": 0.92,
                        "filename": evidence_filename,
                    }
                ],
                similar_cases=[
                    {"source_id": "risk-1", "label": "夸大宣传", "similarity": 0.92, "reason": "相似案例"}
                ],
            )
        )
        session.add(ManualReview(video_id=video_id, task_id="task-1", reason="低置信度", status="pending"))
        session.add(
            AuditAudio(
                audio_id="audio-1",
                video_id=video_id,
                task_id="task-1",
                status="completed",
                provider="qwen_asr",
                model="qwen3-asr-flash",
                prompt_version="audio-risk-v1",
                transcript="这款产品百分百有效。",
                risk=True,
                label="夸大宣传",
                reason="音频转写命中风险关键词：百分百有效",
                confidence=0.86,
                need_human_review=False,
                evidence_segments=[
                    {"text": "这款产品百分百有效。", "label": "夸大宣传", "keyword": "百分百有效"}
                ],
            )
        )
        session.add(
            AuditAd(
                ad_id="ad-1",
                video_id=video_id,
                task_id="task-1",
                status="completed",
                risk=True,
                risk_level="reject",
                label="功效收益承诺",
                reason="广告文案或声音包含明确功效/收益承诺：保证收益。",
                confidence=0.94,
                need_human_review=False,
                missing_materials=[],
                reject_reasons=["广告文案或声音包含明确功效/收益承诺：保证收益。"],
                issues=[
                    {
                        "code": "claim_promise",
                        "label": "功效收益承诺",
                        "level": "reject",
                        "reason": "广告文案或声音包含明确功效/收益承诺：保证收益。",
                        "confidence": 0.94,
                        "evidence": "保证收益",
                    }
                ],
            )
        )
        session.add(TaskStepLog(task_id="task-1", step="probing", status="completed", duration_ms=1200))
        session.add(QwenCallLog(request_id="req-1", task_id="task-1", video_id=video_id, status="failed", latency_ms=800))
        session.add(KnowledgeSource(source_id="risk-1", source_type="image", label="夸大宣传", status="enabled"))
        session.add(KnowledgeFrame(source_id="risk-1", frame_index=0, vector_id=1, model_version="ViT-B-32/openai", enabled=True))
        session.commit()

    task_page = client.get("/api/v1/audit/tasks").json()
    assert task_page["items"][0]["task_id"] == "task-1"
    assert task_page["items"][0]["has_audio"] is True
    assert task_page["items"][0]["audio_status"] == "completed"
    assert task_page["items"][0]["audio_risk"] is True
    assert task_page["items"][0]["audio_label"] == "夸大宣传"
    assert task_page["items"][0]["ad_status"] == "completed"
    assert task_page["items"][0]["ad_label"] == "功效收益承诺"
    assert task_page["summary"]["manual_review"] == 1

    detail = client.get("/api/v1/audit/tasks/task-1/detail").json()
    assert detail["video"]["width"] == 1280
    assert detail["video"]["product_name"] == "收益课"
    assert detail["ad_result"]["risk_level"] == "reject"
    assert detail["ad_result"]["issues"][0]["code"] == "claim_promise"
    assert detail["evidence_frames"][0]["evidence_url"] is None
    assert detail["aggregation"][0]["label"] == "夸大宣传"

    pending = client.get("/api/v1/manual-reviews/pending").json()
    assert pending["total"] == 1
    assert pending["items"][0]["task"]["video_id"] == video_id
    assert pending["items"][0]["audio_result"]["transcript"] == "这款产品百分百有效。"
    assert pending["items"][0]["audio_result"]["evidence_segments"][0]["keyword"] == "百分百有效"
    assert pending["items"][0]["ad_result"]["label"] == "功效收益承诺"

    submit = client.post(
        f"/api/v1/manual-reviews/{video_id}",
        json={"decision": "pass", "reason": "人工确认为正常"},
    )
    assert submit.status_code == 200
    with Session() as session:
        result = session.query(AuditResult).filter_by(video_id=video_id).one()
        task = session.query(AuditTask).filter_by(task_id="task-1").one()
        assert result.risk is False
        assert result.decision_source == "manual_review"
        assert task.status == "completed"

    knowledge = client.get("/api/v1/knowledge/items").json()
    assert knowledge["summary"]["enabled"] == 1
    assert knowledge["items"][0]["frame_count"] == 1

    config = client.get("/api/v1/system/config").json()
    assert config["qwen"]["model"] == "qwen3-vl-plus"
    assert config["qwen"]["prompt_version"] == "risk-review-v1"
    assert config["vector_search"]["collection"] == "risk_frame_embeddings"
    app.dependency_overrides.clear()


def test_manual_review_optional_knowledge_actions(tmp_path, monkeypatch):
    client, Session = _client()
    settings = SimpleNamespace(storage_data_dir=str(tmp_path), allowed_risk_labels=frozenset({"夸大宣传", "正常"}))
    monkeypatch.setattr(manual_review, "get_settings", lambda: settings)
    calls = []
    monkeypatch.setattr(manual_review, "_enqueue_knowledge", lambda *args: calls.append(args))
    video_id = "c" * 32
    evidence_dir = tmp_path / "evidence" / video_id
    evidence_dir.mkdir(parents=True)
    evidence_path = evidence_dir / ("d" * 32 + ".jpg")
    evidence_path.write_bytes(b"image")
    with Session() as session:
      session.add(AuditVideo(video_id=video_id, original_filename="clip.mp4", stored_path="/tmp/clip.mp4", status="manual_review"))
      session.add(AuditTask(task_id="task-manual", video_id=video_id, status="manual_review", current_step="reviewing"))
      session.add(
          AuditResult(
              video_id=video_id,
              task_id="task-manual",
              risk=True,
              label="夸大宣传",
              reason="待复核",
              confidence=0.8,
              decision_source="vector_rule",
              need_human_review=True,
              evidence_frames=[{"frame_id": 1, "frame_index": 0, "file_path": str(evidence_path), "filename": evidence_path.name}],
              similar_cases=[{"source_id": "risk-wrong", "label": "夸大宣传", "similarity": 0.9}],
          )
      )
      session.add(ManualReview(video_id=video_id, task_id="task-manual", reason="低置信度", status="pending"))
      session.add(KnowledgeSource(source_id="risk-wrong", source_type="image", label="夸大宣传", status="enabled", desired_enabled=True))
      session.add(KnowledgeFrame(source_id="risk-wrong", frame_index=0, vector_id=42, model_version="ViT-B-32/openai", enabled=True))
      session.commit()
    response = client.post(
        f"/api/v1/manual-reviews/{video_id}",
        json={
            "decision": "risk",
            "label": "夸大宣传",
            "reason": "人工确认违规",
            "add_to_knowledge": True,
            "mark_similar_case_wrong": True,
        },
    )
    assert response.status_code == 200
    assert "已提交 1 张证据入库" in response.json()["message"]
    assert "已提交 1 个相似案例禁用" in response.json()["message"]
    with Session() as session:
        disabled = session.query(KnowledgeSource).filter_by(source_id="risk-wrong").one()
        created = session.query(KnowledgeSource).filter(KnowledgeSource.source_id != "risk-wrong").one()
        assert disabled.status == "disabled"
        assert disabled.desired_enabled is False
        assert created.status == "processing"
        assert created.external_source_id.startswith(f"manual:{video_id}:")
    assert len(calls) == 2
    app.dependency_overrides.clear()


def test_system_config_draft_and_yaml(tmp_path):
    client, _ = _client()
    settings = SimpleNamespace(
        storage_data_dir=str(tmp_path),
        video_min_duration_seconds=1,
        video_max_duration_seconds=60,
        video_max_file_size_mb=200,
        video_max_width=3840,
        video_max_height=2160,
        frames_minimum_frames=3,
        frames_maximum_frames=12,
        frames_blur_threshold=60.0,
        frames_phash_distance=6,
        frames_maximum_image_width=1280,
        milvus_collection="risk_frame_embeddings",
        milvus_top_k=5,
        milvus_metric_type="COSINE",
        milvus_similarity_threshold=0.85,
        milvus_strong_match_threshold=0.95,
        qwen_enabled=True,
        qwen_model="qwen3-vl-plus",
        qwen_prompt_version="risk-review-v1",
        aggregation_qwen_trigger_min_score=0.75,
        aggregation_qwen_trigger_max_score=0.95,
        qwen_timeout_seconds=60,
        qwen_maximum_retries=3,
        qwen_maximum_concurrency=5,
        qwen_maximum_images=3,
        force_qwen_review=False,
        audio_review_enabled=True,
        audio_required=False,
        audio_asr_provider="disabled",
        audio_asr_model="qwen3-asr-flash",
        audio_asr_timeout_seconds=60,
        audio_asr_maximum_retries=3,
        audio_sample_rate=16000,
        audio_channels=1,
        ad_review_enabled=True,
        ad_required=True,
        ad_sensitive_industries=["医疗", "金融"],
        ad_pre_review_industries=["医疗"],
        ad_prohibited_industries=["烟草", "电子烟"],
        ad_absolute_terms=["最高级"],
        ad_claim_promise_terms=["保证收益"],
        ad_price_misleading_terms=["全网最低"],
        risk_labels=["夸大宣传", "资质缺失", "特殊行业前置审查缺失", "禁投行业", "功效收益承诺", "正常"],
    )
    app.dependency_overrides[get_settings_dep] = lambda: settings
    payload = client.get("/api/v1/system/config").json()
    payload["vector_search"]["top_k"] = 7
    payload["qwen"]["prompt_version"] = "risk-review-v2"
    payload["audio"]["required"] = True
    payload["ad"]["required"] = True
    save = client.put("/api/v1/system/config/draft", json=payload)
    assert save.status_code == 200
    refreshed = client.get("/api/v1/system/config").json()
    assert refreshed["vector_search"]["top_k"] == 7
    assert refreshed["audio"]["required"] is True
    assert refreshed["ad"]["required"] is True
    yaml_text = client.get("/api/v1/system/config/yaml").text
    assert "prompt_version: \"risk-review-v2\"" in yaml_text
    app.dependency_overrides.clear()
