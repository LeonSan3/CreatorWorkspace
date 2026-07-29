from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


project_idea_links = Table(
    "project_idea_links",
    Base.metadata,
    Column("project_id", ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
    Column("idea_id", ForeignKey("ideas.id", ondelete="CASCADE"), primary_key=True),
)

idea_links = Table(
    "idea_links",
    Base.metadata,
    Column("source_idea_id", ForeignKey("ideas.id", ondelete="CASCADE"), primary_key=True),
    Column("target_idea_id", ForeignKey("ideas.id", ondelete="CASCADE"), primary_key=True),
)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class InboxItem(TimestampMixin, Base):
    __tablename__ = "inbox_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    content_type: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(255))
    raw_text: Mapped[Optional[str]] = mapped_column(Text)
    audio_path: Mapped[Optional[str]] = mapped_column(Text)
    attachment_path: Mapped[Optional[str]] = mapped_column(Text)
    transcript: Mapped[Optional[str]] = mapped_column(Text)
    transcript_raw: Mapped[Optional[str]] = mapped_column(Text)
    transcript_edited: Mapped[Optional[str]] = mapped_column(Text)
    summary: Mapped[Optional[str]] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(64), default="manual")
    source_device: Mapped[Optional[str]] = mapped_column(String(128))
    source_document_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("source_documents.id", ondelete="SET NULL")
    )
    source_fragment_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("note_fragments.id", ondelete="SET NULL"), unique=True
    )
    status: Mapped[str] = mapped_column(String(32), default="unprocessed", index=True)
    transcription_status: Mapped[str] = mapped_column(String(32), default="not_requested", index=True)
    analysis_status: Mapped[str] = mapped_column(String(32), default="not_requested")
    transcription_error: Mapped[Optional[str]] = mapped_column(Text)
    analysis_error: Mapped[Optional[str]] = mapped_column(Text)
    detected_language: Mapped[Optional[str]] = mapped_column(String(32))
    audio_duration_seconds: Mapped[Optional[float]] = mapped_column(Float)
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    @property
    def effective_transcript(self) -> str:
        return self.transcript_edited or self.transcript_raw or self.transcript or ""


class Idea(TimestampMixin, Base):
    __tablename__ = "ideas"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[Optional[str]] = mapped_column(Text)
    summary: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="active")
    source_inbox_item_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("inbox_items.id"), unique=True
    )
    source_fragment_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("note_fragments.id", ondelete="SET NULL"), unique=True
    )
    tags: Mapped[Optional[str]] = mapped_column(Text)

    projects: Mapped[list[Project]] = relationship(
        secondary=project_idea_links, back_populates="ideas"
    )


class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text)
    project_type: Mapped[str] = mapped_column(String(32), default="other")
    status: Mapped[str] = mapped_column(String(32), default="idea", index=True)
    current_stage: Mapped[Optional[str]] = mapped_column(String(128))
    next_action: Mapped[Optional[str]] = mapped_column(Text)
    blocker: Mapped[Optional[str]] = mapped_column(Text)
    script_content: Mapped[Optional[str]] = mapped_column(Text)
    storyboard_notes: Mapped[Optional[str]] = mapped_column(Text)
    scene_reference_notes: Mapped[Optional[str]] = mapped_column(Text)
    planned_start: Mapped[Optional[date]] = mapped_column(Date)
    planned_end: Mapped[Optional[date]] = mapped_column(Date)

    ideas: Mapped[list[Idea]] = relationship(
        secondary=project_idea_links, back_populates="projects"
    )
    tasks: Mapped[list[Task]] = relationship(back_populates="project", cascade="all, delete-orphan")
    scenes: Mapped[list[ProjectScene]] = relationship(back_populates="project", cascade="all, delete-orphan")
    shots: Mapped[list[StoryboardShot]] = relationship(back_populates="project", cascade="all, delete-orphan")
    scene_references: Mapped[list[SceneReference]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Task(TimestampMixin, Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="todo", index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    estimated_minutes: Mapped[Optional[int]] = mapped_column(Integer)
    actual_minutes: Mapped[Optional[int]] = mapped_column(Integer)
    due_date: Mapped[Optional[date]] = mapped_column(Date)
    blocker: Mapped[Optional[str]] = mapped_column(Text)

    project: Mapped[Optional[Project]] = relationship(back_populates="tasks")


class ProjectScene(TimestampMixin, Base):
    __tablename__ = "project_scenes"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    sequence_number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255), default="未命名场次")
    scene_type: Mapped[str] = mapped_column(String(32), default="unspecified")
    location: Mapped[Optional[str]] = mapped_column(String(255))
    time_of_day: Mapped[Optional[str]] = mapped_column(String(128))
    weather: Mapped[Optional[str]] = mapped_column(String(128))
    lighting: Mapped[Optional[str]] = mapped_column(Text)
    characters: Mapped[Optional[str]] = mapped_column(Text)
    purpose: Mapped[Optional[str]] = mapped_column(Text)
    action_text: Mapped[Optional[str]] = mapped_column(Text)
    dialogue_text: Mapped[Optional[str]] = mapped_column(Text)
    voiceover_text: Mapped[Optional[str]] = mapped_column(Text)
    sound_music_notes: Mapped[Optional[str]] = mapped_column(Text)
    shooting_notes: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)
    estimated_duration_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="scenes")
    shots: Mapped[list[StoryboardShot]] = relationship(back_populates="scene")


class StoryboardShot(TimestampMixin, Base):
    __tablename__ = "storyboard_shots"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    scene_id: Mapped[Optional[int]] = mapped_column(ForeignKey("project_scenes.id", ondelete="SET NULL"), index=True)
    sequence_number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255), default="未命名镜头")
    shot_size: Mapped[str] = mapped_column(String(32), default="unspecified")
    camera_angle: Mapped[Optional[str]] = mapped_column(String(128))
    camera_movement: Mapped[Optional[str]] = mapped_column(String(128))
    visual_description: Mapped[Optional[str]] = mapped_column(Text)
    action_description: Mapped[Optional[str]] = mapped_column(Text)
    dialogue_excerpt: Mapped[Optional[str]] = mapped_column(Text)
    sound_notes: Mapped[Optional[str]] = mapped_column(Text)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)
    reference_image_path: Mapped[Optional[str]] = mapped_column(Text)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="shots")
    scene: Mapped[Optional[ProjectScene]] = relationship(back_populates="shots")


class SceneReference(TimestampMixin, Base):
    __tablename__ = "scene_references"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    scene_id: Mapped[Optional[int]] = mapped_column(ForeignKey("project_scenes.id", ondelete="SET NULL"), index=True)
    shot_id: Mapped[Optional[int]] = mapped_column(ForeignKey("storyboard_shots.id", ondelete="SET NULL"), index=True)
    file_path: Mapped[str] = mapped_column(Text)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text)
    source: Mapped[Optional[str]] = mapped_column(Text)
    tags: Mapped[Optional[str]] = mapped_column(Text)
    sequence_number: Mapped[int] = mapped_column(Integer, default=1)
    file_hash: Mapped[Optional[str]] = mapped_column(String(64))
    file_missing: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="scene_references")


class Annotation(TimestampMixin, Base):
    __tablename__ = "annotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    target_type: Mapped[str] = mapped_column(String(32), index=True)
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    content: Mapped[str] = mapped_column(Text)


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_type: Mapped[str] = mapped_column(String(32), index=True)
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[Optional[int]] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    result_metadata: Mapped[Optional[str]] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[Optional[str]] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AiCallLog(Base):
    __tablename__ = "ai_call_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), index=True)
    task_type: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), index=True)
    input_character_count: Mapped[int] = mapped_column(Integer, default=0)
    output_character_count: Mapped[int] = mapped_column(Integer, default=0)
    estimated_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[Optional[str]] = mapped_column(String(64))
    error_message: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SourceDocument(Base):
    __tablename__ = "source_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    source_type: Mapped[str] = mapped_column(String(32), index=True)
    source_device: Mapped[Optional[str]] = mapped_column(String(128))
    source_reference: Mapped[Optional[str]] = mapped_column(Text)
    raw_content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    status: Mapped[str] = mapped_column(String(32), default="imported", index=True)

    fragments: Mapped[list[NoteFragment]] = relationship(
        back_populates="source_document", cascade="all, delete-orphan"
    )
    segmentation_batches: Mapped[list[SegmentationBatch]] = relationship(
        back_populates="source_document", cascade="all, delete-orphan"
    )


class SegmentationBatch(Base):
    __tablename__ = "segmentation_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_document_id: Mapped[int] = mapped_column(
        ForeignKey("source_documents.id", ondelete="CASCADE"), index=True
    )
    method: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="completed", index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    source_document: Mapped[SourceDocument] = relationship(back_populates="segmentation_batches")
    fragments: Mapped[list[NoteFragment]] = relationship(back_populates="segmentation_batch")


class NoteFragment(TimestampMixin, Base):
    __tablename__ = "note_fragments"
    __table_args__ = (
        UniqueConstraint("segmentation_batch_id", "sequence_number", name="uq_fragment_batch_sequence"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_document_id: Mapped[int] = mapped_column(
        ForeignKey("source_documents.id", ondelete="CASCADE"), index=True
    )
    segmentation_batch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("segmentation_batches.id", ondelete="SET NULL"), index=True
    )
    sequence_number: Mapped[int] = mapped_column(Integer)
    raw_text: Mapped[str] = mapped_column(Text)
    edited_text: Mapped[Optional[str]] = mapped_column(Text)
    suggested_title: Mapped[Optional[str]] = mapped_column(String(255))
    summary: Mapped[Optional[str]] = mapped_column(Text)
    fragment_type: Mapped[str] = mapped_column(String(32), default="unknown")
    review_status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    start_offset: Mapped[int] = mapped_column(Integer)
    end_offset: Mapped[int] = mapped_column(Integer)

    source_document: Mapped[SourceDocument] = relationship(back_populates="fragments")
    segmentation_batch: Mapped[Optional[SegmentationBatch]] = relationship(back_populates="fragments")

    @property
    def effective_text(self) -> str:
        return self.edited_text if self.edited_text is not None else self.raw_text


class MediaAsset(TimestampMixin, Base):
    __tablename__ = "media_assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    media_type: Mapped[str] = mapped_column(String(32), index=True)
    path: Mapped[str] = mapped_column(Text)
    source_index_path: Mapped[Optional[str]] = mapped_column(Text)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text)
    import_error: Mapped[Optional[str]] = mapped_column(Text)
    is_offline: Mapped[int] = mapped_column(Integer, default=0)


class ProjectMediaLink(Base):
    __tablename__ = "project_media_links"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    media_asset_id: Mapped[int] = mapped_column(ForeignKey("media_assets.id", ondelete="CASCADE"), primary_key=True)
