from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import BigInteger
from sqlalchemy.dialects.postgresql import dialect

from app.config import Settings
from app.models.audit_task import TaskStepLog
from app.models import Base
from app.repositories.task_repository import StepClaim, start_step
from app.utils.file_utils import generate_safe_filename, safe_join
from app.utils.logging_utils import _fixed_service, _message, _sanitize
from scripts.init_milvus import cosine_threshold


def test_metadata_idempotency_and_foreign_keys() -> None:
    frame = Base.metadata.tables["audit_frame"]
    assert any(c.name == "uq_audit_frame_video_frame" for c in frame.constraints)
    assert any(c.name == "uq_audit_hit_frame_milvus" for c in Base.metadata.tables["audit_hit"].constraints)
    assert any(c.name == "uq_knowledge_frame_source_frame" for c in Base.metadata.tables["knowledge_frame"].constraints)
    assert any(c.name == "uq_manual_review_video" for c in Base.metadata.tables["manual_review"].constraints)
    assert "audit_audio" in Base.metadata.tables
    assert any(c.name == "uq_audit_audio_video" for c in Base.metadata.tables["audit_audio"].constraints)
    assert "audio_call_log" in Base.metadata.tables
    assert "audit_ad" in Base.metadata.tables
    assert any(c.name == "uq_audit_ad_video" for c in Base.metadata.tables["audit_ad"].constraints)
    assert "advertiser_id" in Base.metadata.tables["audit_video"].c
    assert isinstance(Base.metadata.tables["audit_hit"].c.milvus_id.type, BigInteger)
    assert Base.metadata.tables["audit_result"].c.task_id.foreign_keys
    assert "reviewed_risk" in Base.metadata.tables["manual_review"].c


def test_file_escape_and_extension_policy(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        safe_join(tmp_path, "../outside")
    with pytest.raises(ValueError):
        safe_join(tmp_path, "escape\\outside")
    with pytest.raises(ValueError):
        generate_safe_filename("jpg/")
    assert safe_join(tmp_path, "child").is_relative_to(tmp_path.resolve())


def test_clip_cosine_contract() -> None:
    assert cosine_threshold(1.0, 0.95)
    assert not cosine_threshold(0.0, 0.85)
    assert not cosine_threshold(-1.0, 0.85)


def test_qwen_official_env_names(monkeypatch) -> None:
    monkeypatch.setenv("QWEN_MAX_RETRIES", "9")
    monkeypatch.setenv("QWEN_MAX_CONCURRENCY", "8")
    monkeypatch.setenv("QWEN_MAX_IMAGES", "2")
    monkeypatch.setenv("QWEN_MAX_OUTPUT_TOKENS", "700")
    settings = Settings(_env_file=None)
    assert (settings.qwen_maximum_retries, settings.qwen_maximum_concurrency,
            settings.qwen_maximum_images, settings.qwen_maximum_output_tokens) == (9, 8, 2, 700)
    assert "ViT-B-32" in settings.clip_model_version and "dim512" in settings.clip_model_version


def test_audio_env_names(monkeypatch) -> None:
    monkeypatch.setenv("AUDIO_ASR_PROVIDER", "qwen_asr")
    monkeypatch.setenv("AUDIO_ASR_MAX_RETRIES", "5")
    settings = Settings(_env_file=None)
    assert settings.audio_asr_provider == "qwen_asr"
    assert settings.audio_asr_maximum_retries == 5
    assert settings.resolved_audio_asr_base_url == settings.qwen_base_url


def test_audio_review_defaults_to_qwen_asr() -> None:
    settings = Settings(_env_file=None)
    assert settings.audio_review_enabled is True
    assert settings.audio_required is True
    assert settings.audio_asr_provider == "qwen_asr"


def test_log_contract_and_sensitive_substrings() -> None:
    event = {"event": "check", "database_url": "postgres://secret", "access_token": "abc",
             "image": "data:image/jpeg;base64," + "x" * 300}
    event = _sanitize(None, None, event)
    event = _message(None, None, event)
    event = _fixed_service(None, None, event)
    assert event["message"] == "check"
    assert event["service"] == "video-audit"
    assert event["database_url"] == event["access_token"] == event["image"] == "[REDACTED]"


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar_one(self):
        return self.value


class _StepSession:
    def __init__(self, status: str | None):
        self.status = status
        self.statements = []

    def execute(self, statement):
        self.statements.append(statement)
        # The first statement is the INSERT ... ON CONFLICT claim.  A failed
        # or skipped row is the only existing row the database may update.
        if len(self.statements) == 1:
            if self.status is None:
                return _Result(TaskStepLog(task_id="t", step="probe", status="started"))
            if self.status in {"failed", "skipped"}:
                return _Result(TaskStepLog(task_id="t", step="probe", status="started"))
            return _Result(None)
        return _Result(TaskStepLog(task_id="t", step="probe", status=self.status))


@pytest.mark.parametrize("existing_status, expected_claim", [
    (None, True), ("completed", False), ("started", False),
    ("failed", True), ("skipped", True),
])
def test_start_step_exclusive_claim(existing_status: str | None, expected_claim: bool) -> None:
    session = _StepSession(existing_status)
    result = start_step(session, "t", "probe")
    assert isinstance(result, StepClaim)
    assert result.claimed is expected_claim
    if not expected_claim:
        assert result.log.status == existing_status


def test_start_step_claim_only_allows_failed_or_skipped() -> None:
    session = _StepSession("started")
    start_step(session, "t", "probe")
    sql = str(session.statements[0].compile(dialect=dialect(), compile_kwargs={"literal_binds": True}))
    assert "status IN" in sql
    assert "failed" in sql and "skipped" in sql
