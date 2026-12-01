"""Celery task for video jobs (own queue: rendering is CPU-heavy, ~5-10 s per video)."""

import logging
import uuid
from datetime import UTC, datetime

from ai_gateway.errors import AllProvidersFailed, GatewayError
from ai_gateway.factory import get_gateway
from app.core.db import get_session_factory
from app.models import Job, JobStatus
from app.services import jobs as job_service
from app.services.batch import Storage
from app.services.video import VideoRunner
from app.workers.celery_app import celery_app

log = logging.getLogger(__name__)


@celery_app.task(
    name="video.render", bind=True, max_retries=1, default_retry_delay=10, time_limit=600, soft_time_limit=540
)
def run_video_job(self, job_id: str) -> None:
    with get_session_factory()() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
            return
        job.status = JobStatus.RUNNING
        job.started_at = job.started_at or datetime.now(UTC)
        job.progress = max(job.progress, 2)
        db.commit()
        try:
            VideoRunner(db, get_gateway(), Storage()).run(job)
        except GatewayError as e:
            code = "content_rejected" if isinstance(e, AllProvidersFailed) and e.all_rejected else e.code
            job_service.mark_failed(db, job, code)
        except Exception as e:
            log.exception("video %s crashed", job_id)
            if self.request.retries < self.max_retries:
                raise self.retry(exc=e) from e
            job_service.mark_failed(db, job, "internal_error")
