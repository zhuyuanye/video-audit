"""Optional real PostgreSQL repository contract test.

Run with RUN_POSTGRES_INTEGRATION=1 and DATABASE_URL pointed at a migrated DB.
"""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from app.models.knowledge_source import KnowledgeSource
from app.repositories.knowledge_repository import add_frame, get_or_create_source


@pytest.mark.integration
def test_postgres_knowledge_upsert_is_atomic() -> None:
    if os.getenv("RUN_POSTGRES_INTEGRATION") != "1":
        pytest.skip("set RUN_POSTGRES_INTEGRATION=1 to run against real PostgreSQL")
    engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    source_id = uuid.uuid4().hex
    with Session(engine) as session:
        source = get_or_create_source(session, source_id, "image")
        same_source = get_or_create_source(session, source_id, "image")
        assert source.id == same_source.id
        first = add_frame(session, source_id, 0, 900001, model_version="test-v1")
        second = add_frame(session, source_id, 0, 900001, model_version="test-v2")
        assert first.id == second.id
        session.execute(delete(KnowledgeSource).where(KnowledgeSource.source_id == source_id))
        session.commit()
