import uuid

from app.services.processing_services import process_podcast
from app.tasks.celery_app import celery_app


@celery_app.task(name="podcasts.process")
def process_podcast_task(podcast_id: str) -> None:
    """Transcript -> chunks -> embeddings -> summary for one podcast."""
    process_podcast(uuid.UUID(podcast_id))
