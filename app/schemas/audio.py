"""音频审核内部结构化契约。"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AudioEvidenceSegment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    start: float | None = Field(default=None, ge=0)
    end: float | None = Field(default=None, ge=0)
    text: str
    label: str | None = None
    keyword: str | None = None


class AudioReviewResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    risk: bool
    label: str
    reason: str
    confidence: float = Field(ge=0, le=1)
    need_human_review: bool = False
    transcript: str = ""
    language: str | None = None
    evidence_segments: list[AudioEvidenceSegment] = Field(default_factory=list)

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str, info):
        allowed = info.context.get("allowed_labels") if info.context else None
        if allowed and value not in allowed:
            raise ValueError("label is not in allowed labels")
        return value

    @field_validator("reason")
    @classmethod
    def non_empty_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason must not be empty")
        return value.strip()


class AudioTranscript(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = ""
    language: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    segments: list[AudioEvidenceSegment] = Field(default_factory=list)
    raw_metadata: dict | None = None
