"""Celery application: FastAPI sends jobs through Redis; the worker runs them.

Start the worker with:  celery -A app.tasks.celery_app worker --loglevel=INFO
"""

from celery import Celery

from app.core.config import get_settings
from app.core.logging import setup_logging

settings = get_settings()
setup_logging(settings.log_level)

celery_app = Celery(
    "podcast_agent",
    broker=settings.redis_url,
    include=[
        "app.tasks.podcast_task",
        "app.tasks.agents_task",
        "app.tasks.evaluation_task",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,  # results live in PostgreSQL, not in Celery
    task_acks_late=True,  # a job is removed from the queue only after it finishes
    worker_prefetch_multiplier=1,  # take one long job at a time
    broker_connection_retry_on_startup=True,
    task_always_eager=settings.celery_task_always_eager,
)
