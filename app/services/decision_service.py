"""Pure decision precedence for the audit pipeline."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from app.services.aggregation_service import LabelAggregate


@dataclass(frozen=True)
class DecisionResult:
    risk: bool
    label: str | None
    reason: str
    confidence: float | None
    decision_source: str
    need_human_review: bool
    evidence_frames: list[Any]
    similar_cases: list[Any]


@dataclass(frozen=True)
class ManualReviewDecision:
    """Explicit human conclusion; risk=False is a valid reviewed outcome."""
    risk: bool | None = None
    label: str | None = None
    reason: str = "人工复核"
    status: str = "pending"
    reviewed_risk: bool | None = None


def _value(value: Any, key: str, default: Any = None) -> Any:
    return value.get(key, default) if isinstance(value, Mapping) else getattr(value, key, default)


def decide(
    *,
    manual_review: Any = None,
    qwen_result: Any = None,
    audio_result: Any = None,
    ad_result: Any = None,
    is_high_confidence: bool = False,
    vector_rule: LabelAggregate | None = None,
    qwen_failed: bool = False,
    audio_failed: bool = False,
    audio_required: bool = False,
    valid_frame_count: int = 1,
    evidence_frames: list[Any] | None = None,
    similar_cases: list[Any] | None = None,
) -> DecisionResult:
    evidence_frames = evidence_frames or []
    similar_cases = similar_cases or []
    if manual_review is not None:
        reviewed_risk = _value(manual_review, "reviewed_risk")
        if reviewed_risk is None:
            reviewed_risk = _value(manual_review, "risk")
        completed = _value(manual_review, "status", "pending") == "completed"
        return DecisionResult(bool(reviewed_risk) if reviewed_risk is not None else True,
                              _value(manual_review, "label"), _value(manual_review, "reason", "人工复核"), None,
                              "manual_review", not completed, evidence_frames, similar_cases)
    if ad_result is not None and _value(ad_result, "risk_level") == "reject":
        return DecisionResult(True, _value(ad_result, "label"), _value(ad_result, "reason", "广告投放规则命中"),
                              _value(ad_result, "confidence"), "ad_rule", False,
                              evidence_frames, similar_cases)
    if ad_result is not None and (
        _value(ad_result, "need_human_review", False) or _value(ad_result, "risk_level") == "manual_review"
    ):
        return DecisionResult(True, _value(ad_result, "label"), _value(ad_result, "reason", "广告业务审核要求人工复核"),
                              _value(ad_result, "confidence"), "manual_review", True,
                              evidence_frames, similar_cases)
    if ad_result is not None and bool(_value(ad_result, "risk", False)):
        return DecisionResult(True, _value(ad_result, "label"), _value(ad_result, "reason", "广告投放规则命中"),
                              _value(ad_result, "confidence"), "ad_rule", False,
                              evidence_frames, similar_cases)
    if valid_frame_count <= 0 or qwen_failed:
        reason = "无有效帧" if valid_frame_count <= 0 else "Qwen 复核失败"
        return DecisionResult(True, None, reason, None, "manual_review", True,
                              evidence_frames, similar_cases)
    if audio_failed and audio_required:
        return DecisionResult(True, _value(audio_result, "label"), "音频审核失败", None,
                              "manual_review", True, evidence_frames, similar_cases)
    if audio_result is not None and _value(audio_result, "need_human_review", False):
        return DecisionResult(True, _value(audio_result, "label"), "音频审核要求人工复核", None,
                              "manual_review", True, evidence_frames, similar_cases)
    if qwen_result is not None and _value(qwen_result, "need_human_review", False):
        return DecisionResult(True, _value(qwen_result, "label"), "Qwen 要求人工复核", None,
                              "manual_review", True, evidence_frames, similar_cases)
    if qwen_result is not None and is_high_confidence and bool(_value(qwen_result, "risk", True)):
        return DecisionResult(True, _value(qwen_result, "label"), _value(qwen_result, "reason", "Qwen 复核"),
                              _value(qwen_result, "confidence"), "qwen_vl", False,
                              evidence_frames, similar_cases)
    if audio_result is not None and bool(_value(audio_result, "risk", False)):
        return DecisionResult(True, _value(audio_result, "label"), _value(audio_result, "reason", "音频规则命中"),
                              _value(audio_result, "confidence"), "audio_rule", False,
                              evidence_frames, similar_cases)
    if qwen_result is not None and is_high_confidence:
        return DecisionResult(bool(_value(qwen_result, "risk", True)),
                              _value(qwen_result, "label"), _value(qwen_result, "reason", "Qwen 复核"),
                              _value(qwen_result, "confidence"), "qwen_vl", False,
                              evidence_frames, similar_cases)
    if qwen_result is not None and not is_high_confidence and vector_rule is None:
        return DecisionResult(True, _value(qwen_result, "label"), "Qwen 置信度不足", None,
                              "manual_review", True, evidence_frames, similar_cases)
    if vector_rule is not None:
        return DecisionResult(True, vector_rule.label, "规则聚合命中", vector_rule.score,
                              "vector_rule", False, evidence_frames, similar_cases)
    return DecisionResult(False, "正常", "未达到风险候选条件", 0.0,
                          "system_fallback", False, evidence_frames, similar_cases)
