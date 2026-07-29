"""审核 API 的请求与响应契约。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AuditAccepted(BaseModel):
    task_id: str
    video_id: str
    status: str


class AuditTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_id: str
    video_id: str
    status: str
    progress: int = Field(ge=0, le=100)
    current_step: str | None = None
    error: str | None = None
    retry_count: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @classmethod
    def from_task(cls, task: Any) -> "AuditTaskResponse":
        return cls(
            task_id=task.task_id, video_id=task.video_id, status=task.status,
            progress=task.progress, current_step=task.current_step,
            error=task.error_message, retry_count=task.retry_count,
            created_at=task.created_at, updated_at=task.updated_at,
        )


class RetryAccepted(BaseModel):
    task_id: str
    status: str
