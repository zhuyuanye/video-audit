"""最终审核结果 API schema（不暴露内部文件路径）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    """对外证据契约；内部 file_path/image_path 永不进入响应。"""
    model_config = ConfigDict(extra="forbid")

    frame_id: int | str
    timestamp: float | None = None
    similarity: float | None = Field(default=None, ge=0, le=1)
    evidence_url: str


class SimilarCase(BaseModel):
    model_config = ConfigDict(extra="ignore")

    frame_id: int | str | None = None
    timestamp: float | None = None
    similarity: float | None = Field(default=None, ge=0, le=1)
    label: str | None = None
    reason: str | None = None


class AudioEvidenceSegment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    start: float | None = Field(default=None, ge=0)
    end: float | None = Field(default=None, ge=0)
    text: str | None = None
    label: str | None = None
    keyword: str | None = None


class AudioResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: str | None = None
    provider: str | None = None
    model: str | None = None
    language: str | None = None
    transcript: str | None = None
    risk: bool | None = None
    label: str | None = None
    reason: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    need_human_review: bool = False
    evidence_segments: list[AudioEvidenceSegment] | None = None


class AdIssue(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str | None = None
    label: str | None = None
    level: str | None = None
    reason: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence: str | None = None


class AdResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: str | None = None
    risk: bool | None = None
    risk_level: str | None = None
    label: str | None = None
    reason: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    need_human_review: bool = False
    missing_materials: list[str] | None = None
    reject_reasons: list[str] | None = None
    issues: list[AdIssue] | None = None


class AuditResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    video_id: str
    task_id: str | None = None
    risk: bool
    label: str | None = None
    reason: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    decision_source: str
    need_human_review: bool
    total_frame_count: int | None = None
    hit_frame_count: int | None = None
    max_similarity: float | None = Field(default=None, ge=0, le=1)
    candidate_label: str | None = None
    evidence_frames: list[Evidence] | None = None
    similar_cases: list[SimilarCase] | None = None
    audio_result: AudioResult | None = None
    ad_result: AdResult | None = None
    created_at: datetime | None = None
