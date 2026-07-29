import json
from pathlib import Path
from types import SimpleNamespace

from creator_workspace.services.summary_service import SummaryResult, SummaryService
from creator_workspace.services.transcription_service import TranscriptionService
from creator_workspace.workers.workflow_runner import SummaryRunnable, TranscriptionRunnable


class FakeBackend:
    def load(self):
        pass

    def transcribe(self, _path, _language):
        segments = [SimpleNamespace(start=0, end=1.5, text="真实转写结果")]
        return iter(segments), SimpleNamespace(language="zh", language_probability=1.0, duration=1.5)


class FailingBackend(FakeBackend):
    def transcribe(self, _path, _language):
        raise RuntimeError("damaged audio")


class CancellingBackend(FakeBackend):
    def __init__(self, cancel):
        self.cancel = cancel

    def transcribe(self, _path, _language):
        def segments():
            self.cancel()
            yield SimpleNamespace(start=0, end=1, text="不应保存")

        return segments(), SimpleNamespace(language="zh", language_probability=1.0, duration=1.0)


class FakeSummary:
    def summarize(self, transcript):
        return SummaryResult("忠实的简短摘要", "fake")


def imported_audio(inbox, tmp_path: Path):
    source = tmp_path / "input.wav"
    source.write_bytes(b"RIFF-test")
    return inbox.import_audio(source)


def run_transcription(inbox, jobs, item, backend):
    job = jobs.create("transcription", "inbox_item", item.id)
    inbox.set_transcription_state(item.id, "queued")
    TranscriptionRunnable(
        job.id, item.id, inbox, jobs, TranscriptionService(backend), lambda *_: None, lambda *_: None
    ).run()
    return job.id


def test_worker_completion_updates_inbox_and_job(services, tmp_path):
    inbox, jobs, _engine = services
    item = imported_audio(inbox, tmp_path)
    job_id = run_transcription(inbox, jobs, item, FakeBackend())
    saved = inbox.get(item.id)
    assert saved.transcription_status == "completed"
    assert saved.transcript_raw == "真实转写结果"
    assert saved.detected_language == "zh"
    completed_job = jobs.get(job_id)
    assert completed_job.status == "completed"
    metadata = json.loads(completed_job.result_metadata)
    assert metadata["segments"][0] == {"start": 0.0, "end": 1.5, "text": "真实转写结果"}


def test_worker_failure_saves_user_readable_error(services, tmp_path):
    inbox, jobs, _engine = services
    item = imported_audio(inbox, tmp_path)
    job_id = run_transcription(inbox, jobs, item, FailingBackend())
    saved = inbox.get(item.id)
    assert saved.transcription_status == "failed"
    assert "damaged audio" in saved.transcription_error
    assert jobs.get(job_id).status == "failed"


def test_worker_honors_cooperative_cancel_request(services, tmp_path):
    inbox, jobs, _engine = services
    item = imported_audio(inbox, tmp_path)
    job = jobs.create("transcription", "inbox_item", item.id)
    inbox.set_transcription_state(item.id, "queued")
    backend = CancellingBackend(lambda: jobs.request_cancel(job.id))
    TranscriptionRunnable(
        job.id,
        item.id,
        inbox,
        jobs,
        TranscriptionService(backend),
        lambda *_: None,
        lambda *_: None,
    ).run()
    assert jobs.get(job.id).status == "cancelled"
    assert inbox.get(item.id).transcription_status == "cancelled"
    assert inbox.get(item.id).transcript_raw is None


def test_completed_transcript_can_generate_summary(services, tmp_path):
    inbox, jobs, _engine = services
    item = imported_audio(inbox, tmp_path)
    run_transcription(inbox, jobs, item, FakeBackend())
    job = jobs.create("summary_generation", "inbox_item", item.id)
    SummaryRunnable(
        job.id, item.id, inbox, jobs, SummaryService(FakeSummary()), lambda *_: None, lambda *_: None
    ).run()
    assert inbox.get(item.id).summary == "忠实的简短摘要"
    assert jobs.get(job.id).status == "completed"
