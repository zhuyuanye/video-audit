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
    source_type: str
    label: str | None = None
    reason: str | None = None
    status: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class KnowledgePage(BaseModel):
    items: list[KnowledgeItem]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)


class KnowledgeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool
