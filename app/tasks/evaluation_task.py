import uuid

from app.tasks.celery_app import celery_app


@celery_app.task(name="evaluation.run")
def run_evaluation_task(evaluation_run_id: str) -> None:
    from app.evaluation.runner import run_evaluation

    run_evaluation(uuid.UUID(evaluation_run_id))