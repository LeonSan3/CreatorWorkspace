"""structured projects

Revision ID: e214f37a1b90
Revises: c84f1a728d03
"""
from alembic import op
import sqlalchemy as sa

revision="e214f37a1b90"; down_revision="c84f1a728d03"; branch_labels=None; depends_on=None

def upgrade():
    common=lambda:(sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False),sa.Column("deleted_at",sa.DateTime(timezone=True)))
    op.create_table("project_scenes",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("project_id",sa.Integer(),sa.ForeignKey("projects.id",ondelete="CASCADE"),nullable=False),sa.Column("sequence_number",sa.Integer(),nullable=False),sa.Column("title",sa.String(255),nullable=False),sa.Column("scene_type",sa.String(32),nullable=False),sa.Column("location",sa.String(255)),sa.Column("time_of_day",sa.String(128)),sa.Column("weather",sa.String(128)),sa.Column("lighting",sa.Text()),sa.Column("characters",sa.Text()),sa.Column("purpose",sa.Text()),sa.Column("action_text",sa.Text()),sa.Column("dialogue_text",sa.Text()),sa.Column("voiceover_text",sa.Text()),sa.Column("sound_music_notes",sa.Text()),sa.Column("shooting_notes",sa.Text()),sa.Column("status",sa.String(32),nullable=False),sa.Column("estimated_duration_seconds",sa.Integer()),*common())
    op.create_index("ix_project_scenes_project_id","project_scenes",["project_id"]); op.create_index("ix_project_scenes_status","project_scenes",["status"])
    op.create_table("storyboard_shots",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("project_id",sa.Integer(),sa.ForeignKey("projects.id",ondelete="CASCADE"),nullable=False),sa.Column("scene_id",sa.Integer(),sa.ForeignKey("project_scenes.id",ondelete="SET NULL")),sa.Column("sequence_number",sa.Integer(),nullable=False),sa.Column("title",sa.String(255),nullable=False),sa.Column("shot_size",sa.String(32),nullable=False),sa.Column("camera_angle",sa.String(128)),sa.Column("camera_movement",sa.String(128)),sa.Column("visual_description",sa.Text()),sa.Column("action_description",sa.Text()),sa.Column("dialogue_excerpt",sa.Text()),sa.Column("sound_notes",sa.Text()),sa.Column("duration_seconds",sa.Integer()),sa.Column("status",sa.String(32),nullable=False),sa.Column("reference_image_path",sa.Text()),*common())
    op.create_index("ix_storyboard_shots_project_id","storyboard_shots",["project_id"]); op.create_index("ix_storyboard_shots_scene_id","storyboard_shots",["scene_id"]); op.create_index("ix_storyboard_shots_status","storyboard_shots",["status"])
    op.create_table("scene_references",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("project_id",sa.Integer(),sa.ForeignKey("projects.id",ondelete="CASCADE"),nullable=False),sa.Column("scene_id",sa.Integer(),sa.ForeignKey("project_scenes.id",ondelete="SET NULL")),sa.Column("shot_id",sa.Integer(),sa.ForeignKey("storyboard_shots.id",ondelete="SET NULL")),sa.Column("file_path",sa.Text(),nullable=False),sa.Column("thumbnail_path",sa.Text()),sa.Column("title",sa.String(255),nullable=False),sa.Column("description",sa.Text()),sa.Column("source",sa.Text()),sa.Column("tags",sa.Text()),sa.Column("sequence_number",sa.Integer(),nullable=False),sa.Column("file_hash",sa.String(64)),sa.Column("file_missing",sa.Boolean(),nullable=False),*common())
    for name in ("project_id","scene_id","shot_id"): op.create_index(f"ix_scene_references_{name}","scene_references",[name])
    from creator_workspace.services.search_service import TRIGGER_SQL, REBUILD_SQL
    connection=op.get_bind()
    for statement in TRIGGER_SQL: connection.exec_driver_sql(statement)
    for statement in REBUILD_SQL[-4:]: connection.execute(sa.text(statement))

def downgrade():
    op.drop_table("scene_references"); op.drop_table("storyboard_shots"); op.drop_table("project_scenes")
