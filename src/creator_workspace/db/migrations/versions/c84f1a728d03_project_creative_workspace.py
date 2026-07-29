"""project creative workspace

Revision ID: c84f1a728d03
Revises: a61de94702c4
"""
from alembic import op
import sqlalchemy as sa

revision = "c84f1a728d03"
down_revision = "a61de94702c4"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("projects", sa.Column("script_content", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("storyboard_notes", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("scene_reference_notes", sa.Text(), nullable=True))

def downgrade():
    op.drop_column("projects", "scene_reference_notes")
    op.drop_column("projects", "storyboard_notes")
    op.drop_column("projects", "script_content")
