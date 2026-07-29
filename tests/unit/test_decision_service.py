from app.services.aggregation_service import LabelAggregate
from app.services.decision_service import ManualReviewDecision, decide


RULE = LabelAggregate("x", 2, 2, .9, .88, .5, 1.0, 0, .86, True)


def test_qwen_evidence_text_does_not_replace_image_evidence():
    image_evidence = [{"frame_id": "frame-1", "url": "/evidence/frame-1.jpg"}]
    result = decide(
        qwen_result={"risk": True, "label": "x", "confidence": .99, "evidence": "画面中存在风险"},
        is_high_confidence=True,
        evidence_frames=image_evidence,
    )

    assert result.evidence_frames == image_evidence


def test_qwen_empty_evidence_does_not_replace_image_evidence():
    image_evidence = [{"frame_id": "frame-1", "url": "/evidence/frame-1.jpg"}]
    result = decide(
        qwen_result={"risk": True, "label": "x", "confidence": .99, "evidence": []},
        is_high_confidence=True,
        evidence_frames=image_evidence,
    )

    assert result.evidence_frames == image_evidence


def test_decision_precedence_and_failures():
    manual = {"label": "manual", "reason": "review"}
    qwen = {"risk": False, "label": "qwen", "reason": "ok", "confidence": .99}
    assert decide(manual_review=manual, qwen_result=qwen, is_high_confidence=True, vector_rule=RULE).decision_source == "manual_review"
    assert decide(qwen_result=qwen, is_high_confidence=True, vector_rule=RULE).decision_source == "qwen_vl"
    assert decide(qwen_result=qwen, is_high_confidence=False, vector_rule=RULE).decision_source == "vector_rule"
    assert decide(valid_frame_count=0).decision_source == "manual_review"
    assert decide(qwen_failed=True, vector_rule=RULE).need_human_review
    assert decide(qwen_failed=True, vector_rule=RULE).risk
    assert decide().decision_source == "system_fallback"
    reviewed = decide(manual_review=ManualReviewDecision(risk=False, label="正常", status="completed"))
    assert reviewed.risk is False and reviewed.need_human_review is False
    assert decide(qwen_result={"need_human_review": True}, is_high_confidence=True).decision_source == "manual_review"
    assert decide(qwen_result=qwen, is_high_confidence=False).decision_source == "manual_review"
    assert decide().label == "正常"
