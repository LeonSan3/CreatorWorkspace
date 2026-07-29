"""unified FTS search and private AI call metadata

Revision ID: a61de94702c4
Revises: 74b53c9f4e11
"""
from alembic import op
import sqlalchemy as sa

from creator_workspace.services.search_service import REBUILD_SQL, SEARCH_TABLE_SQL, TRIGGER_SQL

revision = "a61de94702c4"
down_revision = "74b53c9f4e11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_call_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("task_type", sa.String(64), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("input_character_count", sa.Integer(), nullable=False),
        sa.Column("output_character_count", sa.Integer(), nullable=False),
        sa.Column("estimated_input_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_output_tokens", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_message", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_call_logs_provider", "ai_call_logs", ["provider"])
    op.create_index("ix_ai_call_logs_task_type", "ai_call_logs", ["task_type"])
    op.create_index("ix_ai_call_logs_status", "ai_call_logs", ["status"])
    connection = op.get_bind()
    connection.exec_driver_sql(SEARCH_TABLE_SQL)
    # Freeze this historical migration to the four entity types that existed at this revision.
    for statement in TRIGGER_SQL[:12]:
        connection.exec_driver_sql(statement)
    for statement in REBUILD_SQL[:4]:
        connection.execute(sa.text(statement))


def downgrade() -> None:
    connection = op.get_bind()
    for table in ("inbox_items", "ideas", "source_documents", "note_fragments"):
        for suffix in ("ai", "au", "ad"):
            connection.exec_driver_sql(f"DROP TRIGGER IF EXISTS search_{table}_{suffix}")
    connection.exec_driver_sql("DROP TABLE IF EXISTS search_index")
    op.drop_index("ix_ai_call_logs_status", table_name="ai_call_logs")
    op.drop_index("ix_ai_call_logs_task_type", table_name="ai_call_logs")
    op.drop_index("ix_ai_call_logs_provider", table_name="ai_call_logs")
    op.drop_table("ai_call_logs")
