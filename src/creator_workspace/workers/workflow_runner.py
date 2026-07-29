from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from creator_workspace.core.exceptions import (
    SummaryError,
    TranscriptionCancelled,
    TranscriptionError,
)
from creator_workspace.services.inbox_service import InboxService
from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.job_service import JobService
from creator_workspace.services.note_segmentation_service import NoteSegmentationService
from creator_workspace.services.source_document_service import SourceDocumentService
from creator_workspace.services.summary_service import SummaryService
from creator_workspace.services.transcription_service import TranscriptionService


logger = logging.getLogger("creator_workspace.workers")


class TranscriptionRunnable(QRunnable):
    def __init__(
        self,
        job_id: int,
        inbox_item_id: int,
        inbox_service: InboxService,
        job_service: JobService,
        transcription_service: TranscriptionService,
        notify,
        finished,
    ):
        super().__init__()
        self.job_id = job_id
        self.inbox_item_id = inbox_item_id
        self.inbox_service = inbox_service
        self.job_service = job_service
        self.transcription_service = transcription_service
        self.notify = notify
        self.finished = finished

    def run(self) -> None:
        started = time.monotonic()
        logger.info(
            "job_start job_id=%s inbox_item_id=%s type=transcription",
            self.job_id,
            self.inbox_item_id,
        )
        try:
            item = self.inbox_service.get(self.inbox_item_id)
            if item is None or not item.audio_path:
                raise TranscriptionError("Inbox 音频记录不存在或没有文件路径")
            self.job_service.start(self.job_id)
            self.inbox_service.set_transcription_state(self.inbox_item_id, "running")
            self.notify(self.job_id, self.inbox_item_id)
            result = self.transcription_service.transcribe(
                Path(item.audio_path),
                cancel_check=lambda: self.job_service.is_cancel_requested(self.job_id),
                progress=self._progress,
            )
            if self.job_service.is_cancel_requested(self.job_id):
                raise TranscriptionCancelled("用户请求取消转写")
            self.inbox_service.save_transcription_result(
                self.inbox_item_id,
                text=result.text,
                detected_language=result.detected_language,
                duration_seconds=result.duration_seconds,
            )
            metadata = json.dumps(
                {
                    "segment_count": len(result.segments),
                    "segments": [
                        {"start": segment.start, "end": segment.end, "text": segment.text}
                        for segment in result.segments
                    ],
                    "language": result.detected_language,
                    "language_probability": result.language_probability,
                    "duration_seconds": result.duration_seconds,
                },
                ensure_ascii=False,
            )
            self.job_service.complete(self.job_id, metadata)
            logger.info(
                "job_complete job_id=%s inbox_item_id=%s elapsed_seconds=%.2f",
                self.job_id,
                self.inbox_item_id,
                time.monotonic() - started,
            )
        except TranscriptionCancelled:
            self.inbox_service.set_transcription_state(self.inbox_item_id, "cancelled")
            self.job_service.cancel(self.job_id)
            logger.info("job_cancelled job_id=%s inbox_item_id=%s", self.job_id, self.inbox_item_id)
        except Exception as exc:
            message = self._safe_message(exc)
            self.inbox_service.set_transcription_state(
                self.inbox_item_id, "failed", error=message
            )
            self.job_service.fail(self.job_id, message)
            logger.exception(
                "job_failed job_id=%s inbox_item_id=%s type=transcription",
                self.job_id,
                self.inbox_item_id,
            )
        finally:
            self.finished(self.job_id, self.inbox_item_id)

    def _progress(self, value: float, stage: str) -> None:
        self.job_service.update_progress(self.job_id, value)
        self.notify(self.job_id, self.inbox_item_id)
        logger.info(
            "job_progress job_id=%s inbox_item_id=%s progress=%.0f stage=%s",
            self.job_id,
            self.inbox_item_id,
            value,
            stage,
        )

    @staticmethod
    def _safe_message(exc: Exception) -> str:
        message = str(exc).strip() or exc.__class__.__name__
        return message[:1000]


class SummaryRunnable(QRunnable):
    def __init__(
        self,
        job_id: int,
        inbox_item_id: int,
        inbox_service: InboxService,
        job_service: JobService,
        summary_service: SummaryService,
        notify,
        finished,
    ):
        super().__init__()
        self.job_id = job_id
        self.inbox_item_id = inbox_item_id
        self.inbox_service = inbox_service
        self.job_service = job_service
        self.summary_service = summary_service
        self.notify = notify
        self.finished = finished

    def run(self) -> None:
        try:
            item = self.inbox_service.get(self.inbox_item_id)
            if item is None:
                raise SummaryError("Inbox 记录不存在")
            self.job_service.start(self.job_id)
            self.inbox_service.set_analysis_state(self.inbox_item_id, "running")
            self.job_service.update_progress(self.job_id, 20)
            self.notify(self.job_id, self.inbox_item_id)
            result = self.summary_service.summarize(
                item.effective_transcript or item.raw_text or ""
            )
            if self.job_service.is_cancel_requested(self.job_id):
                self.inbox_service.set_analysis_state(self.inbox_item_id, "cancelled")
                self.job_service.cancel(self.job_id)
            else:
                self.inbox_service.save_summary(self.inbox_item_id, result.text)
                metadata = json.dumps(
                    {"provider": result.provider, "model": result.model}, ensure_ascii=False
                )
                self.job_service.complete(self.job_id, metadata)
        except Exception as exc:
            message = (str(exc).strip() or exc.__class__.__name__)[:1000]
            self.inbox_service.set_analysis_state(self.inbox_item_id, "failed", error=message)
            self.job_service.fail(self.job_id, message)
            logger.exception(
                "job_failed job_id=%s inbox_item_id=%s type=summary_generation",
                self.job_id,
                self.inbox_item_id,
            )
        finally:
            self.finished(self.job_id, self.inbox_item_id)


class NoteSegmentationRunnable(QRunnable):
    def __init__(self, job_id, document_id, documents, fragments, segmentation, jobs, notify, finished):
        super().__init__()
        self.job_id, self.document_id = job_id, document_id
        self.documents, self.fragments, self.segmentation, self.jobs = documents, fragments, segmentation, jobs
        self.notify, self.finished = notify, finished

    def run(self) -> None:
        try:
            document = self.documents.get(self.document_id)
            if document is None:
                raise LookupError("来源文档不存在")
            self.jobs.start(self.job_id)
            self.documents.set_status(self.document_id, "processing")
            self.jobs.update_progress(self.job_id, 20)
            self.notify(self.job_id, self.document_id)
            candidates = self.segmentation.ai_split(document.raw_content)
            if self.jobs.is_cancel_requested(self.job_id):
                self.jobs.cancel(self.job_id)
                self.documents.set_status(self.document_id, "imported")
            else:
                self.jobs.update_progress(self.job_id, 85)
                created = self.fragments.replace_candidates(
                    self.document_id, candidates, method="ai"
                )
                self.jobs.complete(
                    self.job_id,
                    json.dumps({"fragment_count": len(created)}, ensure_ascii=False),
                )
        except Exception as exc:
            message = (str(exc).strip() or exc.__class__.__name__)[:1000]
            self.documents.set_status(self.document_id, "failed")
            self.jobs.fail(self.job_id, message)
            logger.exception("job_failed job_id=%s source_document_id=%s type=note_segmentation", self.job_id, self.document_id)
        finally:
            self.finished(self.job_id, self.document_id)


class FragmentSummaryRunnable(QRunnable):
    def __init__(self, job_id, fragment_id, fragments, summary, jobs, notify, finished):
        super().__init__()
        self.job_id, self.fragment_id = job_id, fragment_id
        self.fragments, self.summary, self.jobs = fragments, summary, jobs
        self.notify, self.finished = notify, finished

    def run(self) -> None:
        try:
            fragment = self.fragments.get(self.fragment_id)
            if fragment is None:
                raise LookupError("候选片段不存在")
            self.jobs.start(self.job_id)
            self.jobs.update_progress(self.job_id, 20)
            self.notify(self.job_id, self.fragment_id)
            result = self.summary.summarize_note_fragment(fragment.effective_text)
            if self.jobs.is_cancel_requested(self.job_id):
                self.jobs.cancel(self.job_id)
            else:
                self.fragments.save_summary(self.fragment_id, result.text)
                self.jobs.complete(
                    self.job_id,
                    json.dumps({"provider": result.provider, "model": result.model}, ensure_ascii=False),
                )
        except Exception as exc:
            message = (str(exc).strip() or exc.__class__.__name__)[:1000]
            self.jobs.fail(self.job_id, message)
            logger.exception("job_failed job_id=%s note_fragment_id=%s type=fragment_summary", self.job_id, self.fragment_id)
        finally:
            self.finished(self.job_id, self.fragment_id)


class WorkflowRunner(QObject):
    """Serial Qt thread-pool scheduler for Whisper and summary jobs."""

    changed = Signal(int, int)

    def __init__(
        self,
        inbox_service: InboxService,
        job_service: JobService,
        transcription_service: TranscriptionService,
        summary_service: SummaryService,
        parent: QObject | None = None,
        *,
        document_service: SourceDocumentService | None = None,
        fragment_service: FragmentService | None = None,
        segmentation_service: NoteSegmentationService | None = None,
    ):
        super().__init__(parent)
        self.inbox_service = inbox_service
        self.job_service = job_service
        self.transcription_service = transcription_service
        self.summary_service = summary_service
        self.document_service = document_service
        self.fragment_service = fragment_service
        self.segmentation_service = segmentation_service
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self._runnables: dict[int, QRunnable] = {}

    def enqueue_transcription(self, inbox_item_id: int, *, force: bool = False) -> int | None:
        item = self.inbox_service.get(inbox_item_id)
        if item is None or item.content_type != "audio" or not item.audio_path:
            return None
        if not Path(item.audio_path).is_file():
            self.inbox_service.set_transcription_state(
                inbox_item_id, "failed", error="音频文件不存在或已被移动"
            )
            return None
        active = self.job_service.active_for_target("transcription", inbox_item_id)
        if active:
            return active.id
        if item.transcription_status == "completed" and not force:
            return None
        job = self.job_service.create("transcription", "inbox_item", inbox_item_id)
        self.inbox_service.set_transcription_state(inbox_item_id, "queued")
        self._start_transcription(job.id, inbox_item_id)
        self.changed.emit(job.id, inbox_item_id)
        return job.id

    def enqueue_summary(self, inbox_item_id: int) -> int | None:
        item = self.inbox_service.get(inbox_item_id)
        if item is None or not (item.effective_transcript or item.raw_text):
            return None
        active = self.job_service.active_for_target("summary_generation", inbox_item_id)
        if active:
            return active.id
        job = self.job_service.create("summary_generation", "inbox_item", inbox_item_id)
        self.inbox_service.set_analysis_state(inbox_item_id, "queued")
        self._start_summary(job.id, inbox_item_id)
        self.changed.emit(job.id, inbox_item_id)
        return job.id

    def enqueue_note_segmentation(self, document_id: int) -> int | None:
        if not self.document_service or not self.fragment_service or not self.segmentation_service:
            return None
        active = self.job_service.active_for_target("note_segmentation", document_id)
        if active:
            return active.id
        job = self.job_service.create("note_segmentation", "source_document", document_id)
        self._start_note_segmentation(job.id, document_id)
        self.changed.emit(job.id, document_id)
        return job.id

    def enqueue_fragment_summaries(self, fragment_ids: list[int]) -> list[int]:
        if not self.fragment_service:
            return []
        job_ids = []
        for fragment_id in fragment_ids:
            fragment = self.fragment_service.get(fragment_id)
            if not fragment or not fragment.effective_text:
                continue
            active = self.job_service.active_for_target("fragment_summary", fragment_id)
            if active:
                job_ids.append(active.id)
                continue
            job = self.job_service.create("fragment_summary", "note_fragment", fragment_id)
            self._start_fragment_summary(job.id, fragment_id)
            self.changed.emit(job.id, fragment_id)
            job_ids.append(job.id)
        return job_ids

    def request_cancel(self, job_id: int) -> None:
        before = self.job_service.get(job_id)
        job = self.job_service.request_cancel(job_id)
        runnable = self._runnables.get(job_id)
        if before and before.status == "queued" and runnable and self.pool.tryTake(runnable):
            self._runnables.pop(job_id, None)
        if job.target_id:
            if job.job_type == "transcription" and job.status == "cancelled":
                self.inbox_service.set_transcription_state(job.target_id, "cancelled")
            elif job.job_type == "summary_generation" and job.status == "cancelled":
                self.inbox_service.set_analysis_state(job.target_id, "cancelled")
        self.changed.emit(job.id, job.target_id or 0)

    def retry(self, job_id: int) -> None:
        job = self.job_service.retry(job_id)
        if not job.target_id:
            return
        if job.job_type == "transcription":
            self.inbox_service.set_transcription_state(job.target_id, "queued")
            self._start_transcription(job.id, job.target_id)
        elif job.job_type == "summary_generation":
            self.inbox_service.set_analysis_state(job.target_id, "queued")
            self._start_summary(job.id, job.target_id)
        elif job.job_type == "note_segmentation":
            self._start_note_segmentation(job.id, job.target_id)
        elif job.job_type == "fragment_summary":
            self._start_fragment_summary(job.id, job.target_id)
        self.changed.emit(job.id, job.target_id)

    def shutdown(self) -> None:
        for job in self.job_service.list_jobs():
            if job.status in {"queued", "running"}:
                self.request_cancel(job.id)
        self.pool.clear()
        self.pool.waitForDone(500)

    def _start_transcription(self, job_id: int, inbox_item_id: int) -> None:
        runnable = TranscriptionRunnable(
            job_id,
            inbox_item_id,
            self.inbox_service,
            self.job_service,
            self.transcription_service,
            self.changed.emit,
            self._finished,
        )
        self._runnables[job_id] = runnable
        self.pool.start(runnable)

    def _start_summary(self, job_id: int, inbox_item_id: int) -> None:
        runnable = SummaryRunnable(
            job_id,
            inbox_item_id,
            self.inbox_service,
            self.job_service,
            self.summary_service,
            self.changed.emit,
            self._finished,
        )
        self._runnables[job_id] = runnable
        self.pool.start(runnable)

    def _start_note_segmentation(self, job_id: int, document_id: int) -> None:
        if not self.document_service or not self.fragment_service or not self.segmentation_service:
            raise RuntimeError("Long note services are not configured")
        runnable = NoteSegmentationRunnable(
            job_id, document_id, self.document_service, self.fragment_service,
            self.segmentation_service, self.job_service, self.changed.emit, self._finished,
        )
        self._runnables[job_id] = runnable
        self.pool.start(runnable)

    def _start_fragment_summary(self, job_id: int, fragment_id: int) -> None:
        if not self.fragment_service:
            raise RuntimeError("Fragment service is not configured")
        runnable = FragmentSummaryRunnable(
            job_id, fragment_id, self.fragment_service, self.summary_service,
            self.job_service, self.changed.emit, self._finished,
        )
        self._runnables[job_id] = runnable
        self.pool.start(runnable)

    def _finished(self, job_id: int, inbox_item_id: int) -> None:
        self._runnables.pop(job_id, None)
        self.changed.emit(job_id, inbox_item_id)
