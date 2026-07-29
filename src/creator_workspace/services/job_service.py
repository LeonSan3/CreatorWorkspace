from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.db.models import BackgroundJob
from creator_workspace.db.session import session_scope


TERMINAL_STATUSES = {"completed", "failed", "cancelled", "interrupted"}


class JobService:
    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    def create(
        self, job_type: str, target_type: str = "system", target_id: int | None = None
    ) -> BackgroundJob:
        with session_scope(self.session_factory) as session:
            job = BackgroundJob(job_type=job_type, target_type=target_type, target_id=target_id)
            session.add(job)
            session.flush()
            return job

    def list_jobs(self) -> list[BackgroundJob]:
        with session_scope(self.session_factory) as session:
            return list(session.scalars(select(BackgroundJob).order_by(BackgroundJob.created_at.desc())))

    def get(self, job_id: int) -> BackgroundJob | None:
        with session_scope(self.session_factory) as session:
            return session.get(BackgroundJob, job_id)

    def start(self, job_id: int) -> BackgroundJob:
        job = self.get(job_id)
        if job is None:
            raise LookupError(job_id)
        return self._transition(
            job_id,
            "running",
            progress=5.0,
            started_at=self._now(),
            finished_at=None,
            cancel_requested=False,
            attempt_count=job.attempt_count + 1,
        )

    def update_progress(self, job_id: int, progress: float) -> BackgroundJob:
        job = self.get(job_id)
        if job is None or job.status != "running":
            raise ValueError("Only running jobs can report progress")
        return self._transition(job_id, "running", progress=max(0.0, min(100.0, progress)))

    def complete(self, job_id: int, result_metadata: str | None = None) -> BackgroundJob:
        return self._transition(
            job_id,
            "completed",
            progress=100.0,
            result_metadata=result_metadata,
            finished_at=self._now(),
        )

    def fail(self, job_id: int, error_message: str) -> BackgroundJob:
        return self._transition(job_id, "failed", error_message=error_message, finished_at=self._now())

    def cancel(self, job_id: int) -> BackgroundJob:
        job = self.get(job_id)
        if job is None:
            raise LookupError(job_id)
        if job.status in TERMINAL_STATUSES:
            return job
        return self._transition(
            job_id, "cancelled", cancel_requested=True, finished_at=self._now()
        )

    def request_cancel(self, job_id: int) -> BackgroundJob:
        job = self.get(job_id)
        if job is None:
            raise LookupError(job_id)
        if job.status == "queued":
            return self.cancel(job_id)
        if job.status != "running":
            return job
        return self._transition(job_id, "running", cancel_requested=True)

    def is_cancel_requested(self, job_id: int) -> bool:
        job = self.get(job_id)
        return bool(job and job.cancel_requested)

    def retry(self, job_id: int) -> BackgroundJob:
        job = self.get(job_id)
        if job is None or job.status not in {"failed", "cancelled", "interrupted"}:
            raise ValueError("Only failed, cancelled or interrupted jobs can be retried")
        return self._transition(
            job_id,
            "queued",
            progress=0.0,
            error_message=None,
            result_metadata=None,
            cancel_requested=False,
            started_at=None,
            finished_at=None,
        )

    def active_for_target(self, job_type: str, target_id: int) -> BackgroundJob | None:
        with session_scope(self.session_factory) as session:
            return session.scalar(
                select(BackgroundJob)
                .where(
                    BackgroundJob.job_type == job_type,
                    BackgroundJob.target_id == target_id,
                    BackgroundJob.status.in_(("queued", "running")),
                )
                .order_by(BackgroundJob.created_at.desc())
            )

    def recover_interrupted(self) -> int:
        with session_scope(self.session_factory) as session:
            jobs = list(session.scalars(select(BackgroundJob).where(BackgroundJob.status == "running")))
            for job in jobs:
                job.status = "interrupted"
                job.error_message = "应用上次运行时中断；任务未自动重跑，可手动重试"
                job.finished_at = self._now()
            return len(jobs)

    def _transition(self, job_id: int, status: str, **values: object) -> BackgroundJob:
        with session_scope(self.session_factory) as session:
            job = session.get(BackgroundJob, job_id)
            if job is None:
                raise LookupError(job_id)
            job.status = status
            for key, value in values.items():
                setattr(job, key, value)
            session.flush()
            return job

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)
