"""segmentation batches and batch-local sequence numbers

Revision ID: 74b53c9f4e11
Revises: 38a47b1d932e
"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = "74b53c9f4e11"
down_revision = "38a47b1d932e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "segmentation_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_document_id", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["source_document_id"], ["source_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_segmentation_batches_source_document_id", "segmentation_batches", ["source_document_id"])
    op.create_index("ix_segmentation_batches_status", "segmentation_batches", ["status"])
    op.create_index("ix_segmentation_batches_is_active", "segmentation_batches", ["is_active"])
    with op.batch_alter_table("note_fragments") as batch:
        batch.add_column(sa.Column("segmentation_batch_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_fragments_segmentation_batch", "segmentation_batches",
            ["segmentation_batch_id"], ["id"], ondelete="SET NULL",
        )

    connection = op.get_bind()
    now = datetime.now(timezone.utc)
    document_ids = [
        row[0]
        for row in connection.execute(
            sa.text("SELECT DISTINCT source_document_id FROM note_fragments ORDER BY source_document_id")
        )
    ]
    for document_id in document_ids:
        result = connection.execute(
            sa.text(
                "INSERT INTO segmentation_batches "
                "(source_document_id, method, status, is_active, created_at, completed_at) "
                "VALUES (:document_id, 'legacy', 'completed', 1, :now, :now)"
            ),
            {"document_id": document_id, "now": now},
        )
        batch_id = result.lastrowid
        rows = list(
            connection.execute(
                sa.text(
                    "SELECT id FROM note_fragments WHERE source_document_id=:document_id "
                    "ORDER BY sequence_number, id"
                ),
                {"document_id": document_id},
            )
        )
        connection.execute(
            sa.text(
                "UPDATE note_fragments SET sequence_number=sequence_number+1000000, "
                "segmentation_batch_id=:batch_id WHERE source_document_id=:document_id"
            ),
            {"batch_id": batch_id, "document_id": document_id},
        )
        for sequence, row in enumerate(rows, 1):
            connection.execute(
                sa.text("UPDATE note_fragments SET sequence_number=:sequence WHERE id=:id"),
                {"sequence": sequence, "id": row[0]},
            )

    with op.batch_alter_table("note_fragments") as batch:
        batch.drop_constraint("uq_fragment_sequence", type_="unique")
        batch.create_unique_constraint(
            "uq_fragment_batch_sequence", ["segmentation_batch_id", "sequence_number"]
        )
        batch.create_index("ix_note_fragments_segmentation_batch_id", ["segmentation_batch_id"])


def downgrade() -> None:
    connection = op.get_bind()
    document_ids = [row[0] for row in connection.execute(sa.text("SELECT DISTINCT source_document_id FROM note_fragments"))]
    for document_id in document_ids:
        rows = list(
            connection.execute(
                sa.text("SELECT id FROM note_fragments WHERE source_document_id=:document_id ORDER BY sequence_number, id"),
                {"document_id": document_id},
            )
        )
        for sequence, row in enumerate(rows, 1):
            connection.execute(
                sa.text("UPDATE note_fragments SET sequence_number=:sequence WHERE id=:id"),
                {"sequence": sequence, "id": row[0]},
            )
    with op.batch_alter_table("note_fragments") as batch:
        batch.drop_index("ix_note_fragments_segmentation_batch_id")
        batch.drop_constraint("uq_fragment_batch_sequence", type_="unique")
        batch.create_unique_constraint("uq_fragment_sequence", ["source_document_id", "sequence_number"])
        batch.drop_constraint("fk_fragments_segmentation_batch", type_="foreignkey")
        batch.drop_column("segmentation_batch_id")
    op.drop_index("ix_segmentation_batches_is_active", table_name="segmentation_batches")
    op.drop_index("ix_segmentation_batches_status", table_name="segmentation_batches")
    op.drop_index("ix_segmentation_batches_source_document_id", table_name="segmentation_batches")
    op.drop_table("segmentation_batches")
