"""知识库 API schema。"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class KnowledgeAccepted(BaseModel):
    source_id: str
    status: str


class KnowledgeItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_id: str
    external_source_id: str | None = None
    source_type: str
    label: str | None = None
    reason: str | None = None
    status: str
    frame_count: int = Field(default=0, ge=0)
    model_version: str | None = None
    enabled: bool = False
    preview_url: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class KnowledgeSummary(BaseModel):
    enabled: int = Field(ge=0)
    processing: int = Field(ge=0)
    disabled: int = Field(ge=0)
    failed: int = Field(ge=0)
    deleted: int = Field(default=0, ge=0)
    model_version: str
    collection: str


class KnowledgePage(BaseModel):
    items: list[KnowledgeItem]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)
    summary: KnowledgeSummary | None = None


class KnowledgeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool
