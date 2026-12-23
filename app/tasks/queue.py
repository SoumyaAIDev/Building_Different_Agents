"""Send a job to the Celery queue, turning a Redis outage into a clear API error."""

import logging

from celery import Task

from app.core.exceptions import ExternalServiceError

logger = logging.getLogger(__name__)


def enqueue(task: Task, *args) -> None:
    try:
        task.delay(*args)
    except Exception as exc:  # Redis down, wrong URL, ...
        logger.exception("Could not queue %s", task.name)
        raise ExternalServiceError(
            "The background job queue is unavailable. Is Redis running?",
            "QUEUE_UNAVAILABLE",
            503,
        ) from exc