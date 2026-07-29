import pytest


def test_job_lifecycle(services):
    _inbox, jobs, _engine = services
    job = jobs.create("transcription", "inbox_item", 7)
    assert job.status == "queued"
    assert jobs.start(job.id).status == "running"
    assert jobs.update_progress(job.id, 42).progress == 42
    completed = jobs.complete(job.id)
    assert completed.status == "completed"
    assert completed.progress == 100
    assert completed.finished_at is not None


def test_cancel_retry_and_failure(services):
    _inbox, jobs, _engine = services
    job = jobs.create("summary_generation")
    jobs.start(job.id)
    assert jobs.cancel(job.id).status == "cancelled"
    assert jobs.retry(job.id).status == "queued"
    jobs.start(job.id)
    failed = jobs.fail(job.id, "temporary error")
    assert failed.status == "failed"
    assert failed.error_message == "temporary error"


def test_progress_requires_running_job(services):
    _inbox, jobs, _engine = services
    job = jobs.create("metadata_scan")
    with pytest.raises(ValueError):
        jobs.update_progress(job.id, 10)


def test_recover_interrupted_job(services):
    _inbox, jobs, _engine = services
    job = jobs.create("media_import")
    jobs.start(job.id)
    assert jobs.recover_interrupted() == 1
    recovered = jobs.get(job.id)
    assert recovered.status == "interrupted"
    assert "中断" in recovered.error_message


def test_running_job_records_cooperative_cancel_request(services):
    _inbox, jobs, _engine = services
    job = jobs.create("transcription", "inbox_item", 3)
    jobs.start(job.id)
    requested = jobs.request_cancel(job.id)
    assert requested.status == "running"
    assert requested.cancel_requested is True
    assert jobs.is_cancel_requested(job.id) is True
