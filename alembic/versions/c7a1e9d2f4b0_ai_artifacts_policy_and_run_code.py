"""AI artifacts, model telemetry, tenant AI policy and run source code.

Revision ID: c7a1e9d2f4b0
Revises: bd5eb75039bd
Create Date: 2026-12-25
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "c7a1e9d2f4b0"
down_revision = "bd5eb75039bd"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("ai_policy", sa.String(32), nullable=False, server_default="local_only"),
    )
    op.add_column(
        "organizations",
        sa.Column("allowed_providers", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column("runs", sa.Column("source_code", sa.Text(), nullable=True))
    op.add_column("runs", sa.Column("test_code", sa.Text(), nullable=True))

    op.create_table(
        "run_artifacts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_run_artifacts_org_id", "run_artifacts", ["org_id"])
    op.create_index("ix_run_artifacts_run_id", "run_artifacts", ["run_id"])
    op.create_index("ix_run_artifacts_kind", "run_artifacts", ["kind"])

    op.create_table(
        "model_calls",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task", sa.String(32), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("prompt_version", sa.String(32), nullable=False, server_default="v1"),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost", sa.Float(), nullable=False, server_default="0"),
        sa.Column("outcome", sa.String(32), nullable=False, server_default="ok"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("cached", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_model_calls_org_id", "model_calls", ["org_id"])
    op.create_index("ix_model_calls_run_id", "model_calls", ["run_id"])

    op.create_table(
        "model_cache",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cache_key", sa.String(128), nullable=False),
        sa.Column("task", sa.String(32), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("response", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_model_cache_org_id", "model_cache", ["org_id"])
    op.create_index("uq_model_cache_org_key", "model_cache", ["org_id", "cache_key"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_model_cache_org_key", table_name="model_cache")
    op.drop_index("ix_model_cache_org_id", table_name="model_cache")
    op.drop_table("model_cache")
    op.drop_index("ix_model_calls_run_id", table_name="model_calls")
    op.drop_index("ix_model_calls_org_id", table_name="model_calls")
    op.drop_table("model_calls")
    op.drop_index("ix_run_artifacts_kind", table_name="run_artifacts")
    op.drop_index("ix_run_artifacts_run_id", table_name="run_artifacts")
    op.drop_index("ix_run_artifacts_org_id", table_name="run_artifacts")
    op.drop_table("run_artifacts")
    op.drop_column("runs", "test_code")
    op.drop_column("runs", "source_code")
    op.drop_column("organizations", "allowed_providers")
    op.drop_column("organizations", "ai_policy")
