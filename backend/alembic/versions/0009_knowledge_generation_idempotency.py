"""Add idempotency keys and one artifact version per generation run.

Revision ID: 2a6e9c81b547
Revises: f12c987ad321
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2a6e9c81b547"
down_revision: str | None = "f12c987ad321"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "processing_runs",
        sa.Column("knowledge_request_key", sa.String(length=128), nullable=True),
        schema="public",
    )
    op.add_column(
        "processing_runs",
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        schema="public",
    )
    op.create_check_constraint(
        "ck_processing_runs_knowledge_request_pair",
        "processing_runs",
        "(knowledge_request_key IS NULL AND request_fingerprint IS NULL) OR "
        "(knowledge_request_key IS NOT NULL AND request_fingerprint IS NOT NULL)",
        schema="public",
    )
    op.create_check_constraint(
        "ck_processing_runs_request_fingerprint",
        "processing_runs",
        "request_fingerprint IS NULL OR request_fingerprint ~ '^[0-9a-f]{64}$'",
        schema="public",
    )
    op.create_index(
        "uq_processing_runs_owner_knowledge_request",
        "processing_runs",
        ["owner_id", "knowledge_request_key"],
        unique=True,
        schema="public",
        postgresql_where=sa.text("knowledge_request_key IS NOT NULL"),
    )
    op.create_index(
        "uq_artifact_versions_originating_run",
        "artifact_versions",
        ["originating_run_id"],
        unique=True,
        schema="public",
        postgresql_where=sa.text("originating_run_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_artifact_versions_originating_run", table_name="artifact_versions", schema="public"
    )
    op.drop_index(
        "uq_processing_runs_owner_knowledge_request", table_name="processing_runs", schema="public"
    )
    op.drop_constraint(
        "ck_processing_runs_request_fingerprint", "processing_runs", schema="public"
    )
    op.drop_constraint(
        "ck_processing_runs_knowledge_request_pair", "processing_runs", schema="public"
    )
    op.drop_column("processing_runs", "request_fingerprint", schema="public")
    op.drop_column("processing_runs", "knowledge_request_key", schema="public")
