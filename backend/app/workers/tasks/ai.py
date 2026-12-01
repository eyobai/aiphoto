"""Celery tasks for AI jobs. They only orchestrate; every provider call goes through ai_gateway."""

import logging
import uuid

from ai_gateway.errors import AllProvidersFailed, GatewayError, RateLimited
from ai_gateway.factory import get_gateway
from ai_gateway.types import SceneRequest
from app.core import storage
from app.core.db import get_session_factory
from app.models import Asset, Job, JobStatus
from app.services import jobs as job_service
from app.workers.celery_app import celery_app

log = logging.getLogger(__name__)


def _load(db, job_id: str) -> Job | None:
    job = db.get(Job, uuid.UUID(job_id))
    if job is None or job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
        return None  # unknown or already finished (duplicate delivery after acks_late)
    return job


def _fail_code(e: GatewayError) -> str:
    if isinstance(e, AllProvidersFailed) and e.all_rejected:
        return "content_rejected"
    return e.code


@celery_app.task(name="ai.scene", bind=True, max_retries=2, default_retry_delay=5)
def run_scene_job(self, job_id: str) -> None:
    with get_session_factory()() as db:
        job = _load(db, job_id)
        if job is None:
            return
        job_service.mark_running(db, job)
        req = SceneRequest(
            prompt=job.input["prompt"],
            aspect_ratio=job.input["aspect_ratio"],
            size=job.input["size"],
            seed=job.input["seed"],
        )
        try:
            image = get_gateway().generate_scene(
                user_id=job.user_id, request=req, charge_key=f"job:{job.id}", job_id=job.id
            )
        except RateLimited as e:
            job_service.mark_failed(db, job, e.code, f"retry in {e.retry_after_seconds}s")
            return
        except GatewayError as e:
            job_service.mark_failed(db, job, _fail_code(e))
            return
        except Exception as e:  # infrastructure trouble: retry; the credit charge is idempotent per job
            log.exception("scene job %s crashed", job_id)
            db.rollback()
            if self.request.retries < self.max_retries:
                raise self.retry(exc=e) from e
            job_service.mark_failed(db, job, "internal_error")
            return
        job_service.mark_succeeded(
            db,
            job,
            {
                "asset_id": image.asset_id,
                "width": image.width,
                "height": image.height,
                "cache_hit": image.cache_hit,
                "credits_spent": image.credits_spent,
            },
        )


@celery_app.task(name="ai.cutout", bind=True, max_retries=2, default_retry_delay=5)
def run_cutout_job(self, job_id: str) -> None:
    with get_session_factory()() as db:
        job = _load(db, job_id)
        if job is None:
            return
        job_service.mark_running(db, job)
        source = db.get(Asset, uuid.UUID(job.input["asset_id"]))
        if source is None:
            job_service.mark_failed(db, job, "invalid_input", "source asset is gone")
            return
        try:
            image = get_gateway().remove_background(
                user_id=job.user_id,
                image=storage.get_bytes(source.storage_key),
                mime_type=source.content_type,
                job_id=job.id,
            )
        except GatewayError as e:
            job_service.mark_failed(db, job, _fail_code(e))
            return
        except Exception as e:
            log.exception("cutout job %s crashed", job_id)
            db.rollback()
            if self.request.retries < self.max_retries:
                raise self.retry(exc=e) from e
            job_service.mark_failed(db, job, "internal_error")
            return
        job_service.mark_succeeded(
            db,
            job,
            {
                "asset_id": image.asset_id,
                "width": image.width,
                "height": image.height,
                "cache_hit": image.cache_hit,
            },
        )
