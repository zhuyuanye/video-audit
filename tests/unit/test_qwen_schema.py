from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.qwen import QwenReviewResult


def valid() -> dict:
    return {
        "risk": True,
        "label": "夸大宣传",
        "reason": "画面出现绝对化功效承诺",
        "confidence": 0.9,
        "need_human_review": False,
        "evidence": ["第1张图片出现保证性宣传话术"],
    }


def test_qwen_result_is_strict_and_validates_label() -> None:
    assert QwenReviewResult.model_validate(valid()).label == "夸大宣传"
    with pytest.raises(ValidationError):
        QwenReviewResult.model_validate({**valid(), "risk": "true"})
    with pytest.raises(ValidationError):
        QwenReviewResult.model_validate({**valid(), "label": "其他"})
    with pytest.raises(ValidationError):
        QwenReviewResult.model_validate({**valid(), "reason": "  "})
    with pytest.raises(ValidationError):
        QwenReviewResult.model_validate({**valid(), "confidence": 1.1})


def test_normal_is_allowed_and_all_fields_are_required() -> None:
    result = QwenReviewResult.model_validate(
        {**valid(), "risk": False, "label": "正常", "reason": "未发现风险"}
    )
    assert result.risk is False
    with pytest.raises(ValidationError):
        QwenReviewResult.model_validate({key: value for key, value in valid().items() if key != "evidence"})


def test_custom_labels_are_supplied_through_validation_context() -> None:
    payload = {**valid(), "label": "自定义风险"}
    with pytest.raises(ValidationError):
        QwenReviewResult.model_validate(payload)
    assert QwenReviewResult.model_validate(
        payload, context={"allowed_labels": {"自定义风险", "正常"}}
    ).label == "自定义风险"
