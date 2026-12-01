from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "aiphoto",
    broker=settings.redis_url,
    backend=None,
    include=["app.workers.tasks.ai", "app.workers.tasks.batch", "app.workers.tasks.video"],
)
celery_app.conf.update(
    task_acks_late=True,  # a job survives a worker crash
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # AI jobs are slow; don't hoard them
    task_time_limit=300,
    task_soft_time_limit=240,
    broker_connection_retry_on_startup=True,
    task_default_queue="default",
    task_routes={"batch.*": {"queue": "batch"}, "video.*": {"queue": "video"}},
    task_always_eager=settings.env == "test",
    task_eager_propagates=True,
)
