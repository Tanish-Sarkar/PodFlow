"""Create owner-scoped durable Storage operation records.

Revision ID: f12c987ad321
Revises: e4a12b9c3d70
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f12c987ad321"
down_revision: str | None = "e4a12b9c3d70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.storage_operations (
            id uuid PRIMARY KEY,
            owner_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
            kind varchar(16) NOT NULL,
            status varchar(16) NOT NULL,
            storage_path text NOT NULL,
            resource_id uuid,
            content_hash varchar(64),
            expected_size integer,
            lease_expires_at timestamptz,
            next_attempt_at timestamptz,
            attempt_count integer NOT NULL DEFAULT 0,
            last_error_code varchar(100),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_storage_operations_kind CHECK (kind IN ('upload', 'delete')),
            CONSTRAINT ck_storage_operations_status
                CHECK (status IN ('pending', 'completed', 'aborted')),
            CONSTRAINT ck_storage_operations_attempt_count CHECK (attempt_count >= 0),
            CONSTRAINT ck_storage_operations_owner_path
                CHECK (split_part(storage_path, '/', 1) = owner_id::text),
            CONSTRAINT ck_storage_operations_upload CHECK (
                kind <> 'upload' OR (content_hash IS NOT NULL AND expected_size IS NOT NULL
                AND content_hash ~ '^[0-9a-f]{64}$' AND expected_size > 0)
            ),
            CONSTRAINT uq_storage_operations_kind_path UNIQUE (kind, storage_path)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_storage_operations_active_upload
        ON public.storage_operations (owner_id, content_hash)
        WHERE kind = 'upload' AND status = 'pending'
    """)
    op.execute("""
        CREATE INDEX ix_storage_operations_pending
        ON public.storage_operations (status, next_attempt_at)
    """)
    op.execute("ALTER TABLE public.storage_operations ENABLE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY owner_scope ON public.storage_operations
        USING (owner_id = nullif(current_setting('app.user_id', true), '')::uuid)
        WITH CHECK (owner_id = nullif(current_setting('app.user_id', true), '')::uuid)
    """)
    op.execute("""
        GRANT SELECT, INSERT, UPDATE ON public.storage_operations TO podflow_runtime
    """)


def downgrade() -> None:
    op.execute("DROP TABLE public.storage_operations")
