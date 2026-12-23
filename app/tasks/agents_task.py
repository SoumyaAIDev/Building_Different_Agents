import uuid

from app.tasks.celery_app import celery_app


@celery_app.task(name="agent.run")
def run_agent_task(run_id: str) -> None:
    from app.agents.research_agent import start_run  # imported here to keep worker start fast

    start_run(uuid.UUID(run_id))


@celery_app.task(name="agent.resume")
def resume_agent_task(run_id: str, approved: bool) -> None:
    from app.agents.research_agent import resume_run

    resume_run(uuid.UUID(run_id), approved)