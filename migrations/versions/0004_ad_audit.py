"""ad audit schema

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-30
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("audit_video", sa.Column("advertiser_id", sa.String(length=128), nullable=True))
    op.add_column("audit_video", sa.Column("product_name", sa.String(length=256), nullable=True))
    op.add_column("audit_video", sa.Column("industry_category", sa.String(length=128), nullable=True))
    op.add_column("audit_video", sa.Column("landing_page_url", sa.String(length=2048), nullable=True))
    op.add_column("audit_video", sa.Column("target_audience", sa.String(length=128), nullable=True))
    op.add_column("audit_video", sa.Column("ad_title", sa.String(length=256), nullable=True))
    op.add_column("audit_video", sa.Column("qualification_status", sa.String(length=32), nullable=True))
    op.add_column("audit_video", sa.Column("pre_review_status", sa.String(length=32), nullable=True))
    op.create_table(
        "audit_ad",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("ad_id", sa.String(length=64), nullable=False, unique=True),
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
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("risk", sa.Boolean(), nullable=True),
        sa.Column("risk_level", sa.String(length=32), nullable=True),
        sa.Column("label", sa.String(length=128), nullable=True),
        sa.Column("reason", sa.String(length=1024), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("need_human_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("missing_materials", sa.JSON(), nullable=True),
        sa.Column("reject_reasons", sa.JSON(), nullable=True),
        sa.Column("issues", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
        sa.UniqueConstraint("video_id", name="uq_audit_ad_video"),
    )


def downgrade() -> None:
    op.drop_table("audit_ad")
    op.drop_column("audit_video", "pre_review_status")
    op.drop_column("audit_video", "qualification_status")
    op.drop_column("audit_video", "ad_title")
    op.drop_column("audit_video", "target_audience")
    op.drop_column("audit_video", "landing_page_url")
    op.drop_column("audit_video", "industry_category")
    op.drop_column("audit_video", "product_name")
    op.drop_column("audit_video", "advertiser_id")
