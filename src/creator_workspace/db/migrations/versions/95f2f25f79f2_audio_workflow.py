"""audio workflow fields and unique Idea source

Revision ID: 95f2f25f79f2
Revises: d0d79561d67a
"""
from alembic import op
import sqlalchemy as sa


revision = "95f2f25f79f2"
down_revision = "d0d79561d67a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("inbox_items") as batch:
        batch.add_column(sa.Column("transcript_raw", sa.Text(), nullable=True))
        batch.add_column(sa.Column("transcript_edited", sa.Text(), nullable=True))
        batch.add_column(sa.Column("transcription_error", sa.Text(), nullable=True))
        batch.add_column(sa.Column("analysis_error", sa.Text(), nullable=True))
        batch.add_column(sa.Column("detected_language", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("audio_duration_seconds", sa.Float(), nullable=True))
        batch.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE inbox_items SET transcript_raw = transcript WHERE transcript IS NOT NULL")
    op.execute("UPDATE inbox_items SET transcription_status = 'not_requested' WHERE transcription_status IN ('pending', 'not_required')")
    op.execute("UPDATE inbox_items SET analysis_status = 'not_requested' WHERE analysis_status = 'not_started'")

    with op.batch_alter_table("background_jobs") as batch:
        batch.add_column(sa.Column("result_metadata", sa.Text(), nullable=True))
        batch.add_column(sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))

    with op.batch_alter_table("ideas") as batch:
        batch.create_unique_constraint("uq_ideas_source_inbox_item_id", ["source_inbox_item_id"])


def downgrade() -> None:
    with op.batch_alter_table("ideas") as batch:
        batch.drop_constraint("uq_ideas_source_inbox_item_id", type_="unique")
    with op.batch_alter_table("background_jobs") as batch:
        batch.drop_column("attempt_count")
        batch.drop_column("cancel_requested")
        batch.drop_column("result_metadata")
    with op.batch_alter_table("inbox_items") as batch:
        for name in (
            "deleted_at", "archived_at", "audio_duration_seconds", "detected_language",
            "analysis_error", "transcription_error", "transcript_edited", "transcript_raw",
        ):
            batch.drop_column(name)
