"""initial schema: 10 张核心表

Revision ID: 0001
Revises:
Create Date: 2026-07-29

手写创建全部 10 表 + 唯一约束 + 索引，offline 也能 render。
表结构对齐 app.models 与架构文档 6.2/6.4。
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. audit_video
    op.create_table(
        "audit_video",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("video_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("original_filename", sa.String(length=512), nullable=True),
        sa.Column("stored_path", sa.String(length=1024), nullable=False),
        sa.Column("file_hash", sa.String(length=64), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("duration", sa.Float(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("codec", sa.String(length=64), nullable=True),
        sa.Column("frame_rate", sa.Float(), nullable=True),
        sa.Column("bit_rate", sa.Integer(), nullable=True),
        sa.Column("has_audio", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )
    op.create_index("ix_audit_video_file_hash", "audit_video", ["file_hash"])

    # 2. audit_task
    op.create_table(
        "audit_task",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "video_id",
            sa.String(length=64),
            sa.ForeignKey("audit_video.video_id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_step", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=1024), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )

    # 3. audit_frame
    op.create_table(
        "audit_frame",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "video_id",
            sa.String(length=64),
            sa.ForeignKey("audit_video.video_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("frame_index", sa.Integer(), nullable=False),
        sa.Column("timestamp", sa.Float(), nullable=False),
        sa.Column("image_path", sa.String(length=1024), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("blur_score", sa.Float(), nullable=True),
        sa.Column("phash", sa.String(length=32), nullable=True),
        sa.Column("is_valid", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("filtered_reason", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("video_id", "frame_index", name="uq_audit_frame_video_frame"),
    )

    # 4. audit_hit
    op.create_table(
        "audit_hit",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "frame_id",
            sa.Integer(),
            sa.ForeignKey("audit_frame.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("milvus_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.String(length=128), nullable=True),
        sa.Column("label", sa.String(length=128), nullable=True),
        sa.Column("reason", sa.String(length=1024), nullable=True),
        sa.Column("similarity", sa.Float(), nullable=False),
        sa.Column("image_path", sa.String(length=1024), nullable=True),
        sa.UniqueConstraint("frame_id", "milvus_id", name="uq_audit_hit_frame_milvus"),
    )

    # 5. audit_result
    op.create_table(
        "audit_result",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "video_id",
            sa.String(length=64),
            sa.ForeignKey("audit_video.video_id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("task_id", sa.String(length=64), sa.ForeignKey("audit_task.task_id", ondelete="SET NULL"), nullable=True),
        sa.Column("risk", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("label", sa.String(length=128), nullable=True),
        sa.Column("reason", sa.String(length=1024), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column(
            "decision_source",
            sa.String(length=32),
            nullable=False,
            server_default="system_fallback",
        ),
        sa.Column(
            "need_human_review",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("total_frame_count", sa.Integer(), nullable=True),
        sa.Column("hit_frame_count", sa.Integer(), nullable=True),
        sa.Column("max_similarity", sa.Float(), nullable=True),
        sa.Column("candidate_label", sa.String(length=128), nullable=True),
        sa.Column("evidence_frames", sa.JSON(), nullable=True),
        sa.Column("similar_cases", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    # 6. knowledge_source
    op.create_table(
        "knowledge_source",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_id", sa.String(length=128), nullable=False, unique=True),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=128), nullable=True),
        sa.Column("reason", sa.String(length=1024), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="processing",
        ),
        sa.Column("file_path", sa.String(length=1024), nullable=True),
        sa.Column("file_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )

    # 7. knowledge_frame
    op.create_table(
        "knowledge_frame",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "source_id",
            sa.String(length=128),
            sa.ForeignKey("knowledge_source.source_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("frame_index", sa.Integer(), nullable=False),
        sa.Column("timestamp", sa.Float(), nullable=True),
        sa.Column("image_path", sa.String(length=1024), nullable=True),
        sa.Column("vector_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("model_version", sa.String(length=128), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("source_id", "frame_index", name="uq_knowledge_frame_source_frame"),
    )

    # 8. qwen_call_log
    op.create_table(
        "qwen_call_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("request_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("task_id", sa.String(length=64), sa.ForeignKey("audit_task.task_id", ondelete="SET NULL"), nullable=True),
        sa.Column("video_id", sa.String(length=64), sa.ForeignKey("audit_video.video_id", ondelete="SET NULL"), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("image_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=True),
        sa.Column("raw_error", sa.String(length=2048), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    # 9. task_step_log
    op.create_table(
        "task_step_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "task_id",
            sa.String(length=64),
            sa.ForeignKey("audit_task.task_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("step", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("task_id", "step", name="uq_task_step_log_task_step"),
    )

    # 10. manual_review
    op.create_table(
        "manual_review",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "video_id",
            sa.String(length=64),
            sa.ForeignKey("audit_video.video_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", sa.String(length=64), sa.ForeignKey("audit_task.task_id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(length=1024), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("reviewer", sa.String(length=128), nullable=True),
        sa.Column("reviewed_label", sa.String(length=128), nullable=True),
        sa.Column("reviewed_note", sa.String(length=1024), nullable=True),
        sa.Column("reviewed_risk", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("video_id", name="uq_manual_review_video"),
    )


def downgrade() -> None:
    op.drop_table("manual_review")
    op.drop_table("task_step_log")
    op.drop_table("qwen_call_log")
    op.drop_table("knowledge_frame")
    op.drop_table("knowledge_source")
    op.drop_table("audit_result")
    op.drop_table("audit_hit")
    op.drop_table("audit_frame")
    op.drop_table("audit_task")
    op.drop_index("ix_audit_video_file_hash", table_name="audit_video")
    op.drop_table("audit_video")
