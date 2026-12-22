"""The background queue. Celery takes jobs from Redis and runs the agents."""

from celery import Celery

from . import desk
from .config import settings

app = Celery("supportdesk", broker=settings.redis_url)
app.conf.update(
    task_ignore_result=True,
    # Take a job off the queue only when it is finished, so a killed worker's job runs again.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=600,
    # Must be longer than task_time_limit, or Redis would hand out a job that is still running.
    broker_transport_options={"visibility_timeout": 900},
    broker_connection_retry_on_startup=True,
)

MAX_FAILURES = 3


@app.task(bind=True, max_retries=None)
def advance(self, conversation_id: str, failures: int = 0) -> None:
    try:
        finished = desk.advance(conversation_id)
    except Exception as error:
        if failures + 1 >= MAX_FAILURES:
            desk.mark_failed(conversation_id)
            raise
        raise self.retry(
            exc=error, args=(conversation_id, failures + 1), countdown=2 ** (failures + 1)
        ) from error
    if not finished:
        # Another worker has this conversation. Look again soon, in case there is new work.
        raise self.retry(countdown=2)
