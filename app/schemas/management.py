"""管理后台聚合接口 schema。

这些 schema 面向前端读取，不改变审核主链路的任务/结果契约。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DashboardSummary(BaseModel):
    total_today: int = Field(ge=0)
    processing: int = Field(ge=0)
    completed: int = Field(ge=0)
    risk: int = Field(ge=0)
    manual_review: int = Field(ge=0)
    qwen_calls: int = Field(ge=0)
    qwen_average_latency_seconds: float = Field(ge=0)


class AuditTaskListItem(BaseModel):
    task_id: str
    video_id: str
    external_video_id: str | None = None
    filename: str | None = None
    duration_seconds: float | None = None
    status: str
    progress: int = Field(ge=0, le=100)
    risk: bool | None = None
    label: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    need_human_review: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    current_step: str | None = None
    error: str | None = None
    force_qwen_review: bool = False
    has_audio: bool | None = None
    audio_status: str | None = None
    audio_risk: bool | None = None
    audio_label: str | None = None
    audio_need_human_review: bool = False
    ad_status: str | None = None
    ad_risk: bool | None = None
    ad_label: str | None = None
    ad_risk_level: str | None = None
    ad_need_human_review: bool = False


class AuditTaskPage(BaseModel):
    items: list[AuditTaskListItem]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)
    summary: DashboardSummary


class AuditVideoMetadata(BaseModel):
    video_url: str | None = None
    external_video_id: str | None = None
    callback_url: str | None = None
    width: int | None = None
    height: int | None = None
    frame_rate: float | None = None
    codec: str | None = None
    file_size_mb: float | None = Field(default=None, ge=0)
    has_audio: bool | None = None
    advertiser_id: str | None = None
    product_name: str | None = None
    industry_category: str | None = None
    landing_page_url: str | None = None
    target_audience: str | None = None
    ad_title: str | None = None
    qualification_status: str | None = None
    pre_review_status: str | None = None


class FinalResultSnapshot(BaseModel):
    risk: bool | None = None
    label: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    reason: str | None = None
    decision_source: str | None = None
    need_human_review: bool = False
    hit_frame_count: int | None = Field(default=None, ge=0)
    total_frame_count: int | None = Field(default=None, ge=0)
    max_similarity: float | None = Field(default=None, ge=0, le=1)
    rule_score: float | None = Field(default=None, ge=0, le=1)
    candidate_label: str | None = None


class QwenResultSummary(BaseModel):
    model: str | None = None
    prompt_version: str | None = None
    latency_ms: int | None = Field(default=None, ge=0)
    status: str | None = None
    retry_count: int | None = Field(default=None, ge=0)


class AudioEvidenceSegmentSummary(BaseModel):
    start: float | None = Field(default=None, ge=0)
    end: float | None = Field(default=None, ge=0)
    text: str | None = None
    label: str | None = None
    keyword: str | None = None


class AudioResultSummary(BaseModel):
    enabled: bool = True
    status: str | None = None
    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    language: str | None = None
    transcript: str | None = None
    risk: bool | None = None
    label: str | None = None
    reason: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    need_human_review: bool = False
    evidence_segments: list[AudioEvidenceSegmentSummary] = Field(default_factory=list)


class AdIssueSummary(BaseModel):
    code: str | None = None
    label: str | None = None
    level: str | None = None
    reason: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence: str | None = None


class AdResultSummary(BaseModel):
    enabled: bool = True
    status: str | None = None
    risk: bool | None = None
    risk_level: str | None = None
    label: str | None = None
    reason: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    need_human_review: bool = False
    missing_materials: list[str] = Field(default_factory=list)
    reject_reasons: list[str] = Field(default_factory=list)
    issues: list[AdIssueSummary] = Field(default_factory=list)


class EvidenceFrameDetail(BaseModel):
    frame_id: int | str
    frame_index: int | None = None
    timestamp: float | None = None
    blur_score: float | None = Field(default=None, ge=0)
    similarity: float | None = Field(default=None, ge=0, le=1)
    hit_label: str | None = None
    similar_case_id: str | None = None
    evidence_url: str | None = None


class SimilarCaseDetail(BaseModel):
    source_id: str | None = None
    label: str | None = None
    similarity: float | None = Field(default=None, ge=0, le=1)
    reason: str | None = None


class AggregationLabelItem(BaseModel):
    label: str
    score: float = Field(ge=0, le=1)


class TaskStepItem(BaseModel):
    name: str
    label: str
    state: Literal["done", "current", "waiting", "failed"]
    duration_seconds: int | None = Field(default=None, ge=0)


class AuditTaskDetailResponse(BaseModel):
    task: AuditTaskListItem
    video: AuditVideoMetadata
    final_result: FinalResultSnapshot | None = None
    qwen_result: QwenResultSummary | None = None
    audio_result: AudioResultSummary | None = None
    ad_result: AdResultSummary | None = None
    evidence_frames: list[EvidenceFrameDetail] = Field(default_factory=list)
    similar_cases: list[SimilarCaseDetail] = Field(default_factory=list)
    aggregation: list[AggregationLabelItem] = Field(default_factory=list)
    steps: list[TaskStepItem] = Field(default_factory=list)


class SystemHealthItem(BaseModel):
    name: str
    detail: str
    state: Literal["ok", "warn", "failed"]


class VideoConfigSnapshot(BaseModel):
    min_duration_seconds: int
    max_duration_seconds: int
    max_file_size_mb: int
    max_resolution: str
    formats: list[str]


class FrameConfigSnapshot(BaseModel):
    min: int
    max: int
    blur_threshold: float
    phash_distance: int
    max_image_width: int


class VectorSearchConfigSnapshot(BaseModel):
    collection: str
    top_k: int
    metric: str
    similarity_threshold: float
    strong_match_threshold: float


class QwenConfigSnapshot(BaseModel):
    enabled: bool
    model: str
    prompt_version: str
    trigger_min_score: float
    trigger_max_score: float
    timeout_seconds: int
    max_retries: int
    max_concurrency: int
    max_images: int
    force_qwen_review: bool


class AudioConfigSnapshot(BaseModel):
    enabled: bool
    required: bool
    asr_provider: str
    asr_model: str
    timeout_seconds: int
    max_retries: int
    sample_rate: int
    channels: int


class AdConfigSnapshot(BaseModel):
    enabled: bool
    required: bool
    sensitive_industries: list[str]
    pre_review_industries: list[str]
    prohibited_industries: list[str]
    absolute_terms: list[str]
    claim_promise_terms: list[str]
    price_misleading_terms: list[str]


class SystemConfigSnapshot(BaseModel):
    video: VideoConfigSnapshot
    frames: FrameConfigSnapshot
    vector_search: VectorSearchConfigSnapshot
    qwen: QwenConfigSnapshot
    audio: AudioConfigSnapshot
    ad: AdConfigSnapshot
    labels: list[str]
    health: list[SystemHealthItem]
    draft_saved_at: datetime | None = None


class SystemConfigDraftResponse(BaseModel):
    ok: bool
    saved_at: datetime
    message: str


class ManualReviewPage(BaseModel):
    items: list[AuditTaskDetailResponse]
    total: int = Field(ge=0)


class ManualReviewSubmit(BaseModel):
    decision: Literal["risk", "pass", "continue"]
    label: str | None = None
    reason: str
    add_to_knowledge: bool = False
    mark_similar_case_wrong: bool = False
    reviewer: str | None = None


class ManualReviewSubmitResponse(BaseModel):
    ok: bool
    video_id: str
    status: str
    message: str
