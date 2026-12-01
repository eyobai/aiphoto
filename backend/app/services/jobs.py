"""Job lifecycle helpers shared by the API and the workers."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job, JobStatus, JobType


def get_or_create_job(
    db: Session, *, user_id: uuid.UUID, type: JobType, input: dict[str, Any], idempotency_key: str
) -> tuple[Job, bool]:
    """Returns (job, created). The same idempotency key returns the existing job."""
    existing = db.scalar(select(Job).where(Job.user_id == user_id, Job.idempotency_key == idempotency_key))
    if existing is not None:
        return existing, False
    job = Job(user_id=user_id, type=type, input=input, idempotency_key=idempotency_key)
    db.add(job)
    db.flush()
    return job, True


def mark_running(db: Session, job: Job) -> None:
    job.status = JobStatus.RUNNING
    job.started_at = job.started_at or datetime.now(UTC)
    job.progress = max(job.progress, 5)
    db.commit()


def mark_succeeded(db: Session, job: Job, result: dict[str, Any]) -> None:
    job.status = JobStatus.SUCCEEDED
    job.result = result
    job.progress = 100
    job.error = None
    job.finished_at = datetime.now(UTC)
    db.commit()


def mark_failed(db: Session, job: Job, code: str, message: str | None = None) -> None:
    job.status = JobStatus.FAILED
    job.error = code
    job.result = {"error": code, "message": message} if message else {"error": code}
    job.finished_at = datetime.now(UTC)
    db.commit()
