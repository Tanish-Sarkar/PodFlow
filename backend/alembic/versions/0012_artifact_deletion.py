"""Allow owners to delete their artifacts and related records."""

from alembic import op

revision = "c32ab450e671"
down_revision = "5b2f21cd8a41"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT DELETE ON TABLE public.knowledge_artifacts TO podflow_runtime")
    op.execute("""
        CREATE POLICY knowledge_artifacts_owner_delete ON public.knowledge_artifacts
        FOR DELETE TO podflow_runtime
        USING (owner_id = nullif(current_setting('app.user_id', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY knowledge_artifacts_owner_delete ON public.knowledge_artifacts")
    op.execute("REVOKE DELETE ON TABLE public.knowledge_artifacts FROM podflow_runtime")
