"""知识库素材与帧数据访问。"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.knowledge_source import KnowledgeFrame, KnowledgeSource


def create_source(
    session: Session,
    source_id: str,
    source_type: str,
    external_source_id: str | None = None,
    label: str | None = None,
    reason: str | None = None,
    status: str = "processing",
    file_path: str | None = None,
    file_hash: str | None = None,
    desired_enabled: bool = True,
) -> KnowledgeSource:
    """创建知识库素材记录。"""
    values = dict(
        source_id=source_id,
        external_source_id=external_source_id,
        source_type=source_type,
        label=label,
        reason=reason,
        status=status,
        file_path=file_path,
        file_hash=file_hash,
        desired_enabled=desired_enabled,
    )
    return session.execute(insert(KnowledgeSource).values(**values).on_conflict_do_update(
        index_elements=[KnowledgeSource.source_id], set_=values).returning(KnowledgeSource)).scalar_one()


def get_by_source_id(session: Session, source_id: str) -> KnowledgeSource | None:
    """按 source_id 查询。"""
    stmt = select(KnowledgeSource).where(KnowledgeSource.source_id == source_id)
    return session.execute(stmt).scalar_one_or_none()


def get_or_create_source(
    session: Session,
    source_id: str,
    source_type: str,
    **fields: Any,
) -> KnowledgeSource:
    """按 source_id 获取或创建素材记录。"""
    values = {"source_id": source_id, "source_type": source_type, **fields}
    if fields:
        stmt = insert(KnowledgeSource).values(**values).on_conflict_do_update(
            index_elements=[KnowledgeSource.source_id], set_=fields).returning(KnowledgeSource)
    else:
        stmt = insert(KnowledgeSource).values(**values).on_conflict_do_nothing(
            index_elements=[KnowledgeSource.source_id]).returning(KnowledgeSource)
    result = session.execute(stmt).scalar_one_or_none()
    return result if result is not None else get_by_source_id(session, source_id)  # type: ignore[return-value]


def update_source_status(
    session: Session, source_id: str, status: str
) -> None:
    """更新素材状态。"""
    session.execute(update(KnowledgeSource).where(KnowledgeSource.source_id == source_id).values(status=status))


def set_source_desired_enabled(session: Session, source_id: str, desired_enabled: bool) -> None:
    """更新素材期望启用状态。"""
    session.execute(
        update(KnowledgeSource)
        .where(KnowledgeSource.source_id == source_id)
        .values(desired_enabled=desired_enabled)
    )


def list_sources(
    session: Session,
    status: str | None = None,
) -> list[KnowledgeSource]:
    """列出知识库素材，可按状态过滤。"""
    stmt = select(KnowledgeSource)
    if status is not None:
        stmt = stmt.where(KnowledgeSource.status == status)
    return list(session.execute(stmt).scalars().all())


def add_frame(
    session: Session,
    source_id: str,
    frame_index: int,
    vector_id: int,
    model_version: str,
    timestamp: float | None = None,
    image_path: str | None = None,
    enabled: bool = True,
) -> KnowledgeFrame:
    """新增知识库帧。"""
    values = dict(
        source_id=source_id,
        frame_index=frame_index,
        vector_id=vector_id,
        timestamp=timestamp,
        image_path=image_path,
        model_version=model_version,
        enabled=enabled,
    )
    return session.execute(insert(KnowledgeFrame).values(**values).on_conflict_do_update(
        constraint="uq_knowledge_frame_source_frame", set_=values).returning(KnowledgeFrame)).scalar_one()


def list_frames_by_source(session: Session, source_id: str) -> list[KnowledgeFrame]:
    """列出某素材的全部帧。"""
    stmt = (
        select(KnowledgeFrame)
        .where(KnowledgeFrame.source_id == source_id)
        .order_by(KnowledgeFrame.frame_index)
    )
    return list(session.execute(stmt).scalars().all())


def get_frame_by_vector_id(session: Session, vector_id: int) -> KnowledgeFrame | None:
    """按 Milvus 主键 vector_id 查询帧。"""
    stmt = select(KnowledgeFrame).where(KnowledgeFrame.vector_id == vector_id)
    return session.execute(stmt).scalar_one_or_none()


def set_frame_enabled(
    session: Session, vector_id: int, enabled: bool
) -> None:
    """启用/禁用某帧。"""
    session.execute(update(KnowledgeFrame).where(KnowledgeFrame.vector_id == vector_id).values(enabled=enabled))
