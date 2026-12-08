"""Allow extraction attempts to target a resource before a version exists.

Revision ID: e4a12b9c3d70
Revises: d3b8f4a91c20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4a12b9c3d70"
down_revision: str | None = "d3b8f4a91c20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("processing_runs", sa.Column("extraction_resource_id", sa.UUID(), nullable=True),
                  schema="public")
    op.add_column("processing_runs", sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
                  schema="public")
    op.create_foreign_key(
        "fk_processing_runs_extraction_resource", "processing_runs", "resources",
        ["extraction_resource_id"], ["id"], source_schema="public", referent_schema="public",
        ondelete="CASCADE",
    )
    op.create_index(
        "uq_processing_runs_active_extraction", "processing_runs", ["extraction_resource_id"],
        unique=True, schema="public",
        postgresql_where=sa.text(
            "extraction_resource_id IS NOT NULL AND status IN ('queued', 'running')"
        ),
    )
    op.create_index(
        "ix_processing_runs_extraction_created", "processing_runs",
        ["extraction_resource_id", "created_at"], schema="public",
    )
    op.execute("""ALTER POLICY owner_scope ON public.processing_runs
        USING (
            owner_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND (extraction_resource_id IS NULL OR EXISTS (
                SELECT 1 FROM public.resources r
                WHERE r.id = processing_runs.extraction_resource_id
                  AND r.owner_id = processing_runs.owner_id
            ))
        )
        WITH CHECK (
            owner_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND (extraction_resource_id IS NULL OR EXISTS (
                SELECT 1 FROM public.resources r
                WHERE r.id = processing_runs.extraction_resource_id
                  AND r.owner_id = processing_runs.owner_id
            ))
        )""")


def downgrade() -> None:
    op.execute("""ALTER POLICY owner_scope ON public.processing_runs
        USING (owner_id = nullif(current_setting('app.user_id', true), '')::uuid)
        WITH CHECK (owner_id = nullif(current_setting('app.user_id', true), '')::uuid)""")
    op.drop_index("ix_processing_runs_extraction_created", table_name="processing_runs",
                  schema="public")
    op.drop_index("uq_processing_runs_active_extraction", table_name="processing_runs",
                  schema="public")
    op.drop_constraint("fk_processing_runs_extraction_resource", "processing_runs",
                       type_="foreignkey", schema="public")
    op.drop_column("processing_runs", "lease_expires_at", schema="public")
    op.drop_column("processing_runs", "extraction_resource_id", schema="public")
