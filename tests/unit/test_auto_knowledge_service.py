from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base
from app.models.knowledge_source import KnowledgeSource
from app.services.auto_knowledge_service import (
    should_auto_ingest,
    stage_evidence_for_auto_knowledge,
)


def test_should_auto_ingest_guardrails(clean_settings):
    assert should_auto_ingest(risk=True, label="夸大宣传", confidence=.86,
                              need_human_review=False, manual_confirmed=False,
                              settings=clean_settings)
    assert not should_auto_ingest(risk=True, label="夸大宣传", confidence=.84,
                                  need_human_review=False, manual_confirmed=False,
                                  settings=clean_settings)
    assert not should_auto_ingest(risk=False, label="正常", confidence=1,
                                  need_human_review=False, manual_confirmed=False,
                                  settings=clean_settings)
    strict = SimpleNamespace(auto_knowledge_ingest_enabled=True,
                             auto_knowledge_require_manual_confirmation=True,
                             auto_knowledge_min_confidence=.85)
    assert not should_auto_ingest(risk=True, label="夸大宣传", confidence=.99,
                                  need_human_review=False, manual_confirmed=False,
                                  settings=strict)
    assert should_auto_ingest(risk=True, label="夸大宣传", confidence=None,
                              need_human_review=False, manual_confirmed=True,
                              settings=strict)


def test_stage_evidence_for_auto_knowledge_copies_and_dedupes(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    evidence = tmp_path / "evidence.jpg"
    evidence.write_bytes(b"image")
    settings = SimpleNamespace(storage_data_dir=str(tmp_path))
    with Session() as session:
        first = stage_evidence_for_auto_knowledge(
            session,
            settings=settings,
            video_id="video-1",
            evidence_frames=[{"frame_index": 0, "file_path": str(evidence)}],
            label="夸大宣传",
            reason="人工确认违规",
            origin="manual",
        )
        session.commit()
        second = stage_evidence_for_auto_knowledge(
            session,
            settings=settings,
            video_id="video-1",
            evidence_frames=[{"frame_index": 0, "file_path": str(evidence)}],
            label="夸大宣传",
            reason="人工确认违规",
            origin="manual",
        )
        source = session.query(KnowledgeSource).one()
    assert first.created_count == 1
    assert second.created_count == 0 and second.skipped_count == 1
    assert source.external_source_id == "manual:video-1:0"
    assert source.status == "processing"
    assert source.file_hash
    assert (tmp_path / "knowledge" / "auto").is_dir()
