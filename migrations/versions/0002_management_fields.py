"""management contract fields

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-29
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("audit_video", sa.Column("external_video_id", sa.String(length=128), nullable=True))
    op.add_column("audit_video", sa.Column("callback_url", sa.String(length=2048), nullable=True))
    op.add_column(
        "audit_task",
        sa.Column("force_qwen_review", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("knowledge_source", sa.Column("external_source_id", sa.String(length=128), nullable=True))
    op.add_column(
        "knowledge_source",
        sa.Column("desired_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("knowledge_source", "desired_enabled")
    op.drop_column("knowledge_source", "external_source_id")
    op.drop_column("audit_task", "force_qwen_review")
    op.drop_column("audit_video", "callback_url")
    op.drop_column("audit_video", "external_video_id")
