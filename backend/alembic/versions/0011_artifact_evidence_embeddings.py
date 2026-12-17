"""Persist owner-scoped embeddings for immutable artifact evidence clips.

Revision ID: 5b2f21cd8a41
Revises: d410d42f01ac
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "5b2f21cd8a41"
down_revision: str | None = "d410d42f01ac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chat_messages",
        sa.Column("retrieval_mode", sa.String(24)),
        schema="public",
    )
    op.create_check_constraint(
        "ck_chat_messages_retrieval_mode",
        "chat_messages",
        "retrieval_mode IS NULL OR "
        "(role = 'assistant' AND retrieval_mode IN ('hybrid', 'keyword_fallback'))",
        schema="public",
    )
    op.execute("SET LOCAL search_path TO public, extensions")
    op.execute(
        """
        CREATE TABLE public.artifact_evidence_embeddings (
            artifact_version_id uuid NOT NULL
                REFERENCES public.artifact_versions(id) ON DELETE CASCADE,
            evidence_id varchar(300) NOT NULL CHECK (evidence_id <> ''),
            embedding_model varchar(200) NOT NULL CHECK (embedding_model <> ''),
            dimensions integer NOT NULL CHECK (dimensions > 0),
            text_hash varchar(64) NOT NULL
                CHECK (text_hash ~ '^[0-9a-f]{64}$'),
            embedding vector NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_artifact_evidence_embeddings PRIMARY KEY (
                artifact_version_id, evidence_id, embedding_model, dimensions
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_artifact_evidence_embeddings_version_model "
        "ON public.artifact_evidence_embeddings "
        "(artifact_version_id, embedding_model, dimensions)"
    )
    owner_predicate = (
        "EXISTS (SELECT 1 FROM public.artifact_versions v "
        "JOIN public.knowledge_artifacts a ON a.id = v.artifact_id "
        "WHERE v.id = artifact_evidence_embeddings.artifact_version_id "
        "AND a.owner_id = nullif(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "ALTER TABLE public.artifact_evidence_embeddings ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "CREATE POLICY owner_scope ON public.artifact_evidence_embeddings "
        f"USING ({owner_predicate}) WITH CHECK ({owner_predicate})"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.artifact_evidence_embeddings FROM PUBLIC"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.artifact_evidence_embeddings FROM podflow_runtime"
    )
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN "
        "EXECUTE 'REVOKE ALL ON TABLE public.artifact_evidence_embeddings FROM anon'; "
        "END IF; "
        "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN "
        "EXECUTE 'REVOKE ALL ON TABLE public.artifact_evidence_embeddings FROM authenticated'; "
        "END IF; END $$"
    )
    op.execute(
        "GRANT SELECT, INSERT ON TABLE public.artifact_evidence_embeddings "
        "TO podflow_runtime"
    )
    op.execute(
        "GRANT UPDATE (text_hash, embedding, created_at) "
        "ON TABLE public.artifact_evidence_embeddings TO podflow_runtime"
    )


def downgrade() -> None:
    op.execute("DROP TABLE public.artifact_evidence_embeddings")
    op.drop_constraint(
        "ck_chat_messages_retrieval_mode", "chat_messages", schema="public"
    )
    op.drop_column("chat_messages", "retrieval_mode", schema="public")
