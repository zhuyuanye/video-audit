"""audio audit schema

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-30
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_audio",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("audio_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "video_id",
            sa.String(length=64),
            sa.ForeignKey("audit_video.video_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            sa.String(length=64),
            sa.ForeignKey("audit_task.task_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("audio_path", sa.String(length=1024), nullable=True),
        sa.Column("format", sa.String(length=32), nullable=True),
        sa.Column("sample_rate", sa.Integer(), nullable=True),
        sa.Column("channels", sa.Integer(), nullable=True),
        sa.Column("duration", sa.Float(), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("transcript", sa.String(length=12000), nullable=True),
        sa.Column("language", sa.String(length=32), nullable=True),
        sa.Column("asr_confidence", sa.Float(), nullable=True),
        sa.Column("risk", sa.Boolean(), nullable=True),
        sa.Column("label", sa.String(length=128), nullable=True),
        sa.Column("reason", sa.String(length=1024), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("need_human_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("evidence_segments", sa.JSON(), nullable=True),
        sa.Column("raw_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
        sa.UniqueConstraint("video_id", name="uq_audit_audio_video"),
    )
    op.create_table(
        "audio_call_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("request_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "task_id",
            sa.String(length=64),
            sa.ForeignKey("audit_task.task_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "video_id",
            sa.String(length=64),
            sa.ForeignKey("audit_video.video_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=True),
        sa.Column("raw_error", sa.String(length=2048), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("audio_call_log")
    op.drop_table("audit_audio")
