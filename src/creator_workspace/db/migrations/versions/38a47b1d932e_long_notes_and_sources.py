"""long note source documents, fragments and traceability

Revision ID: 38a47b1d932e
Revises: 95f2f25f79f2
"""
from alembic import op
import sqlalchemy as sa


revision = "38a47b1d932e"
down_revision = "95f2f25f79f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_device", sa.String(length=128), nullable=True),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column("raw_content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("content_hash"),
    )
    op.create_index("ix_source_documents_content_hash", "source_documents", ["content_hash"])
    op.create_index("ix_source_documents_source_type", "source_documents", ["source_type"])
    op.create_index("ix_source_documents_status", "source_documents", ["status"])
    op.create_table(
        "note_fragments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_document_id", sa.Integer(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("edited_text", sa.Text(), nullable=True),
        sa.Column("suggested_title", sa.String(length=255), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("fragment_type", sa.String(length=32), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=False),
        sa.Column("end_offset", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["source_document_id"], ["source_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_document_id", "sequence_number", name="uq_fragment_sequence"),
    )
    op.create_index("ix_note_fragments_source_document_id", "note_fragments", ["source_document_id"])
    op.create_index("ix_note_fragments_review_status", "note_fragments", ["review_status"])

    with op.batch_alter_table("inbox_items") as batch:
        batch.add_column(sa.Column("source_document_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("source_fragment_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_inbox_source_document", "source_documents", ["source_document_id"], ["id"], ondelete="SET NULL")
        batch.create_foreign_key("fk_inbox_source_fragment", "note_fragments", ["source_fragment_id"], ["id"], ondelete="SET NULL")
        batch.create_unique_constraint("uq_inbox_source_fragment", ["source_fragment_id"])
    with op.batch_alter_table("ideas") as batch:
        batch.add_column(sa.Column("source_fragment_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_ideas_source_fragment", "note_fragments", ["source_fragment_id"], ["id"], ondelete="SET NULL")
        batch.create_unique_constraint("uq_ideas_source_fragment", ["source_fragment_id"])


def downgrade() -> None:
    with op.batch_alter_table("ideas") as batch:
        batch.drop_constraint("uq_ideas_source_fragment", type_="unique")
        batch.drop_constraint("fk_ideas_source_fragment", type_="foreignkey")
        batch.drop_column("source_fragment_id")
    with op.batch_alter_table("inbox_items") as batch:
        batch.drop_constraint("uq_inbox_source_fragment", type_="unique")
        batch.drop_constraint("fk_inbox_source_fragment", type_="foreignkey")
        batch.drop_constraint("fk_inbox_source_document", type_="foreignkey")
        batch.drop_column("source_fragment_id")
        batch.drop_column("source_document_id")
    op.drop_index("ix_note_fragments_review_status", table_name="note_fragments")
    op.drop_index("ix_note_fragments_source_document_id", table_name="note_fragments")
    op.drop_table("note_fragments")
    op.drop_index("ix_source_documents_status", table_name="source_documents")
    op.drop_index("ix_source_documents_source_type", table_name="source_documents")
    op.drop_index("ix_source_documents_content_hash", table_name="source_documents")
    op.drop_table("source_documents")
