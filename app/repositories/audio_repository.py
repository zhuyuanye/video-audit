"""音频审核数据访问。"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_audio import AuditAudio, AudioCallLog


def get_by_video_id(session: Session, video_id: str) -> AuditAudio | None:
    stmt = select(AuditAudio).where(AuditAudio.video_id == video_id)
    return session.execute(stmt).scalar_one_or_none()


def upsert_audio(
    session: Session,
    video_id: str,
    task_id: str | None = None,
    **fields: Any,
) -> AuditAudio:
    """按 video_id 幂等写入音频审核记录。"""
    audio = get_by_video_id(session, video_id)
    if audio is None:
        audio = AuditAudio(
            audio_id=uuid.uuid4().hex,
            video_id=video_id,
            task_id=task_id,
            **fields,
        )
        session.add(audio)
        session.flush()
        return audio
    audio.task_id = task_id
    for key, value in fields.items():
        if hasattr(audio, key):
            setattr(audio, key, value)
    session.flush()
    return audio


def add_call_log(
    session: Session,
    *,
    task_id: str | None,
    video_id: str | None,
    provider: str | None,
    model: str | None,
    prompt_version: str | None,
    status: str,
    latency_ms: int | None = None,
    retry_count: int | None = None,
    raw_error: str | None = None,
) -> AudioCallLog:
    log = AudioCallLog(
        request_id=uuid.uuid4().hex,
        task_id=task_id,
        video_id=video_id,
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        status=status,
        latency_ms=latency_ms,
        retry_count=retry_count,
        raw_error=raw_error,
    )
    session.add(log)
    session.flush()
    return log
