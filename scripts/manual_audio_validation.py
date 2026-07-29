"""Run a real, local audio workflow without storing transcript text in console logs."""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from creator_workspace.db.session import create_sqlite_engine, make_session_factory, migrate_database
from creator_workspace.services.idea_service import IdeaService
from creator_workspace.services.inbox_service import InboxService
from creator_workspace.services.job_service import JobService
from creator_workspace.services.summary_service import DisabledSummaryProvider, SummaryService
from creator_workspace.services.transcription_service import FasterWhisperBackend, TranscriptionService
from creator_workspace.workers.workflow_runner import WorkflowRunner


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path("data/manual-validation/workflow"))
    parser.add_argument("--model", default="tiny")
    parser.add_argument("--timeout", type=float, default=600)
    args = parser.parse_args()

    database_path = args.data_dir / "database" / "creator_workspace.db"
    migrate_database(database_path)
    engine = create_sqlite_engine(database_path)
    factory = make_session_factory(engine)
    inbox = InboxService(factory, args.data_dir)
    jobs = JobService(factory)
    ideas = IdeaService(factory)
    transcription = TranscriptionService(
        FasterWhisperBackend(args.model, "cpu", "int8")
    )
    application = QCoreApplication.instance() or QCoreApplication([])
    runner = WorkflowRunner(
        inbox,
        jobs,
        transcription,
        SummaryService(DisabledSummaryProvider()),
    )
    item = inbox.import_audio(args.audio)
    job_id = runner.enqueue_transcription(item.id)
    if job_id is None:
        raise RuntimeError("Could not enqueue real transcription")
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        application.processEvents()
        job = jobs.get(job_id)
        if job and job.status in {"completed", "failed", "cancelled", "interrupted"}:
            break
        time.sleep(0.05)
    saved = inbox.get(item.id)
    job = jobs.get(job_id)
    if not saved or not job or job.status != "completed":
        raise RuntimeError(f"Real transcription did not complete: {job.status if job else 'missing'}")
    original = saved.transcript_raw
    if not original:
        raise RuntimeError("Real transcription produced no text")
    inbox.save_edited_transcript(item.id, original + " [manual edit validation]")
    if inbox.get(item.id).transcript_raw != original:
        raise RuntimeError("Original transcript was overwritten")
    inbox.restore_original_transcript(item.id)
    inbox.save_summary(item.id, "公开测试音频的手动验证摘要。")
    idea, created = ideas.convert_from_inbox(item.id)
    if not created or idea.source_inbox_item_id != item.id:
        raise RuntimeError("Idea source link validation failed")
    runner.shutdown()
    engine.dispose()

    reopened_engine = create_sqlite_engine(database_path)
    reopened_inbox = InboxService(make_session_factory(reopened_engine), args.data_dir)
    persisted = reopened_inbox.get(item.id)
    if not persisted or persisted.transcript_raw != original:
        raise RuntimeError("Restart persistence validation failed")
    reopened_engine.dispose()
    print(
        "REAL WORKFLOW OK",
        f"job={job_id}",
        f"item={item.id}",
        f"idea={idea.id}",
        f"language={saved.detected_language}",
        f"duration={saved.audio_duration_seconds}",
        f"characters={len(original)}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

