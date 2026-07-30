from __future__ import annotations

from types import SimpleNamespace

from app.services.decision_service import decide


def test_audio_risk_overrides_high_confidence_qwen_pass():
    qwen = SimpleNamespace(risk=False, label="正常", reason="画面正常", confidence=0.96, need_human_review=False)
    audio = SimpleNamespace(risk=True, label="夸大宣传", reason="音频命中保证收益", confidence=0.86, need_human_review=False)
    decision = decide(qwen_result=qwen, audio_result=audio, is_high_confidence=True, valid_frame_count=3)
    assert decision.risk is True
    assert decision.decision_source == "audio_rule"
    assert decision.label == "夸大宣传"


def test_required_audio_failure_is_manual_review():
    decision = decide(audio_failed=True, audio_required=True, valid_frame_count=3)
    assert decision.decision_source == "manual_review"
    assert decision.need_human_review is True
    assert "音频" in decision.reason
