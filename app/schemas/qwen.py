"""Qwen-VL 返回值的严格契约。"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictStr, ValidationInfo, field_validator


DEFAULT_RISK_LABELS = frozenset(("夸大宣传", "违背社会良好风尚", "无科学事实依据", "性感低俗", "暴恐", "正常"))


class QwenReviewResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    risk: StrictBool
    label: StrictStr
    reason: StrictStr
    confidence: StrictFloat = Field(ge=0.0, le=1.0)
    need_human_review: StrictBool
    evidence: list[StrictStr]

    @field_validator("label")
    @classmethod
    def label_is_allowed(cls, value: str, info: ValidationInfo) -> str:
        allowed = info.context.get("allowed_labels") if isinstance(info.context, dict) else None
        if value not in (allowed or DEFAULT_RISK_LABELS):
            raise ValueError("label is not in the configured risk label dictionary")
        return value

    @field_validator("reason")
    @classmethod
    def reason_is_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason must not be empty")
        return value


# 兼容调用方对“模型输出”这一名称的使用。
QwenOutput = QwenReviewResult
