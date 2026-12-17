"""Add durable chat turn state and citation snapshots.

Revision ID: d410d42f01ac
Revises: 2a6e9c81b547
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d410d42f01ac"
down_revision: str | None = "2a6e9c81b547"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("request_id", sa.Uuid(), nullable=True), schema="public")
    op.add_column(
        "chat_messages", sa.Column("request_fingerprint", sa.String(64), nullable=True), schema="public"
    )
    op.add_column("chat_messages", sa.Column("status", sa.String(16), nullable=True), schema="public")
    op.add_column(
        "chat_messages", sa.Column("failure_code", sa.String(100), nullable=True), schema="public"
    )
    op.add_column(
        "chat_messages",
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"),
        schema="public",
    )
    op.add_column(
        "chat_messages",
        sa.Column("generation_started_at", sa.DateTime(timezone=True), nullable=True),
        schema="public",
    )
    op.add_column(
        "chat_messages",
        sa.Column("parent_message_id", sa.Uuid(), nullable=True),
        schema="public",
    )
    op.execute(
        "UPDATE public.chat_messages SET status = 'failed', "
        "failure_code = 'legacy_unanswered' WHERE role = 'user'"
    )
    op.create_foreign_key(
        "fk_chat_messages_parent", "chat_messages", "chat_messages",
        ["parent_message_id"], ["id"], source_schema="public", referent_schema="public",
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        "ck_chat_messages_turn_state", "chat_messages",
        "(role = 'user' AND status IN ('pending', 'generating', 'answered', 'failed') "
        "AND parent_message_id IS NULL) OR "
        "(role IN ('assistant', 'system') AND status IS NULL)", schema="public",
    )
    op.create_check_constraint(
        "ck_chat_messages_request_pair", "chat_messages",
        "(request_id IS NULL AND request_fingerprint IS NULL) OR "
        "(request_id IS NOT NULL AND request_fingerprint ~ '^[0-9a-f]{64}$')",
        schema="public",
    )
    op.create_check_constraint(
        "ck_chat_messages_attempt", "chat_messages", "attempt >= 0", schema="public"
    )
    op.create_check_constraint(
        "ck_chat_messages_parent_role", "chat_messages",
        "parent_message_id IS NULL OR role = 'assistant'", schema="public",
    )
    op.create_index(
        "uq_chat_messages_request", "chat_messages", ["conversation_id", "request_id"],
        unique=True, schema="public", postgresql_where=sa.text("request_id IS NOT NULL"),
    )
    op.create_index(
        "uq_chat_messages_parent", "chat_messages", ["parent_message_id"], unique=True,
        schema="public", postgresql_where=sa.text("parent_message_id IS NOT NULL"),
    )

    op.add_column(
        "message_citations", sa.Column("artifact_version_id", sa.Uuid(), nullable=True), schema="public"
    )
    op.add_column(
        "message_citations", sa.Column("artifact_title", sa.Text(), nullable=True), schema="public"
    )
    op.add_column(
        "message_citations", sa.Column("source_title", sa.Text(), nullable=True), schema="public"
    )
    op.add_column(
        "message_citations", sa.Column("evidence_id", sa.String(300), nullable=True), schema="public"
    )
    op.add_column(
        "message_citations",
        sa.Column("locator", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'{}'::jsonb")), schema="public",
    )
    op.create_foreign_key(
        "fk_message_citations_artifact_scope",
        "message_citations",
        "message_artifact_versions",
        ["message_id", "artifact_version_id"],
        ["message_id", "artifact_version_id"],
        source_schema="public",
        referent_schema="public",
        ondelete="CASCADE",
    )
    op.execute(
        "ALTER POLICY owner_scope ON public.message_citations "
        "USING ((EXISTS (SELECT 1 FROM public.chat_messages m "
        "JOIN public.conversations c ON c.id = m.conversation_id "
        "WHERE m.id = message_citations.message_id AND "
        "c.owner_id = nullif(current_setting('app.user_id', true), '')::uuid)) "
        "AND (resource_chunk_id IS NULL OR EXISTS (SELECT 1 FROM public.resource_chunks ch "
        "JOIN public.resource_versions v ON v.id = ch.resource_version_id "
        "JOIN public.resources r ON r.id = v.resource_id "
        "WHERE ch.id = message_citations.resource_chunk_id AND "
        "r.owner_id = nullif(current_setting('app.user_id', true), '')::uuid)) "
        "AND (resource_version_id IS NULL OR EXISTS (SELECT 1 FROM public.resource_versions v "
        "JOIN public.resources r ON r.id = v.resource_id WHERE v.id = message_citations.resource_version_id "
        "AND r.owner_id = nullif(current_setting('app.user_id', true), '')::uuid)) "
        "AND (artifact_version_id IS NULL OR EXISTS (SELECT 1 "
        "FROM public.message_artifact_versions mav JOIN public.chat_messages m ON m.id = mav.message_id "
        "JOIN public.conversations c ON c.id = m.conversation_id "
        "JOIN public.artifact_versions av ON av.id = mav.artifact_version_id "
        "JOIN public.knowledge_artifacts a ON a.id = av.artifact_id "
        "WHERE mav.message_id = message_citations.message_id "
        "AND mav.artifact_version_id = message_citations.artifact_version_id "
        "AND c.owner_id = nullif(current_setting('app.user_id', true), '')::uuid "
        "AND a.owner_id = c.owner_id))) "
        "WITH CHECK ((EXISTS (SELECT 1 FROM public.chat_messages m "
        "JOIN public.conversations c ON c.id = m.conversation_id "
        "WHERE m.id = message_citations.message_id AND "
        "c.owner_id = nullif(current_setting('app.user_id', true), '')::uuid)) "
        "AND (resource_version_id IS NULL OR EXISTS (SELECT 1 FROM public.resource_versions v "
        "JOIN public.resources r ON r.id = v.resource_id WHERE v.id = message_citations.resource_version_id "
        "AND r.owner_id = nullif(current_setting('app.user_id', true), '')::uuid)) "
        "AND (artifact_version_id IS NULL OR EXISTS (SELECT 1 "
        "FROM public.message_artifact_versions mav JOIN public.chat_messages m ON m.id = mav.message_id "
        "JOIN public.conversations c ON c.id = m.conversation_id "
        "JOIN public.artifact_versions av ON av.id = mav.artifact_version_id "
        "JOIN public.knowledge_artifacts a ON a.id = av.artifact_id "
        "WHERE mav.message_id = message_citations.message_id "
        "AND mav.artifact_version_id = message_citations.artifact_version_id "
        "AND c.owner_id = nullif(current_setting('app.user_id', true), '')::uuid "
        "AND a.owner_id = c.owner_id)))"
    )
    op.execute(
        "GRANT UPDATE (status, failure_code, attempt, generation_started_at) "
        "ON TABLE public.chat_messages TO podflow_runtime"
    )


def downgrade() -> None:
    op.execute("DROP POLICY owner_scope ON public.message_citations")
    original_policy = """EXISTS (
      SELECT 1 FROM public.chat_messages m
      JOIN public.conversations c ON c.id = m.conversation_id
      WHERE m.id = message_citations.message_id
        AND c.owner_id = nullif(current_setting('app.user_id', true), '')::uuid
    ) AND (
      resource_chunk_id IS NULL OR EXISTS (
        SELECT 1 FROM public.resource_chunks ch
        JOIN public.resource_versions v ON v.id = ch.resource_version_id
        JOIN public.resources r ON r.id = v.resource_id
        WHERE ch.id = message_citations.resource_chunk_id
          AND r.owner_id = nullif(current_setting('app.user_id', true), '')::uuid
      )
    ) AND (
      resource_version_id IS NULL OR EXISTS (
        SELECT 1 FROM public.resource_versions v
        JOIN public.resources r ON r.id = v.resource_id
        WHERE v.id = message_citations.resource_version_id
          AND r.owner_id = nullif(current_setting('app.user_id', true), '')::uuid
      )
    )"""
    op.execute(
        "CREATE POLICY owner_scope ON public.message_citations "
        f"USING ({original_policy}) WITH CHECK ({original_policy})"
    )
    op.execute(
        "REVOKE UPDATE (status, failure_code, attempt, generation_started_at) "
        "ON TABLE public.chat_messages FROM podflow_runtime"
    )
    op.drop_constraint(
        "fk_message_citations_artifact_scope", "message_citations", schema="public"
    )
    for name in (
        "locator", "evidence_id", "source_title", "artifact_title", "artifact_version_id"
    ):
        op.drop_column("message_citations", name, schema="public")
    op.drop_index("uq_chat_messages_parent", table_name="chat_messages", schema="public")
    op.drop_index("uq_chat_messages_request", table_name="chat_messages", schema="public")
    for name in (
        "ck_chat_messages_parent_role", "ck_chat_messages_attempt", "ck_chat_messages_request_pair",
        "ck_chat_messages_turn_state",
    ):
        op.drop_constraint(name, "chat_messages", schema="public")
    op.drop_constraint("fk_chat_messages_parent", "chat_messages", schema="public")
    for name in (
        "parent_message_id", "generation_started_at", "attempt", "failure_code", "status",
        "request_fingerprint", "request_id",
    ):
        op.drop_column("chat_messages", name, schema="public")
