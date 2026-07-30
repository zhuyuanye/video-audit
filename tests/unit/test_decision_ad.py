from __future__ import annotations

from types import SimpleNamespace

from app.services.decision_service import decide


def test_ad_reject_overrides_high_confidence_qwen_pass() -> None:
    qwen = SimpleNamespace(risk=False, label="正常", reason="画面正常", confidence=0.98, need_human_review=False)
    ad = SimpleNamespace(
        risk=True,
        risk_level="reject",
        label="禁投行业",
        reason="命中禁投行业：电子烟。",
        confidence=0.99,
        need_human_review=False,
    )
    decision = decide(qwen_result=qwen, ad_result=ad, is_high_confidence=True, valid_frame_count=3)
    assert decision.risk is True
    assert decision.decision_source == "ad_rule"
    assert decision.label == "禁投行业"


def test_ad_missing_materials_enter_manual_review() -> None:
    ad = SimpleNamespace(
        risk=True,
        risk_level="manual_review",
        label="资质缺失",
        reason="广告投放资料缺失：广告主 ID。",
        confidence=0.84,
        need_human_review=True,
    )
    decision = decide(ad_result=ad, valid_frame_count=3)
    assert decision.decision_source == "manual_review"
    assert decision.need_human_review is True
    assert decision.label == "资质缺失"
