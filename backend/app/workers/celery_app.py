"""Celery + Redis worker with automatic FastAPI BackgroundTasks fallback when Redis is absent."""
from fastapi import BackgroundTasks

from ..core.config import CELERY_BROKER_URL, CELERY_RESULT_BACKEND
from ..core.diagnostics import log_event

celery_app = None
if CELERY_BROKER_URL:
    try:
        from celery import Celery

        celery_app = Celery("contextly", broker=CELERY_BROKER_URL, backend=CELERY_RESULT_BACKEND or CELERY_BROKER_URL)
        celery_app.conf.update(task_serializer="json", accept_content=["json"], result_serializer="json", task_acks_late=True)

        @celery_app.task(name="contextly.ingest_document", bind=True, max_retries=2)
        def ingest_document_task(self, document_id: str, storage_key: str | None = None, url: str | None = None, run_id: str | None = None):
            from ..ingestion.pipeline import ingest_document

            try:
                ingest_document(document_id=document_id, storage_key=storage_key, url=url, run_id=run_id)
            except Exception as exc:
                raise self.retry(exc=exc, countdown=10)
    except Exception as exc:
        log_event("celery.init_failed", level="warning", error=str(exc))
        celery_app = None


def enqueue_ingestion(
    bg: BackgroundTasks,
    *,
    document_id: str,
    storage_key: str | None = None,
    url: str | None = None,
    run_id: str | None = None,
) -> str:
    """Dispatch ingestion to Celery if Redis/Celery is configured and reachable, else FastAPI BackgroundTasks."""
    from ..ingestion.pipeline import ingest_document

    if celery_app is not None and CELERY_BROKER_URL:
        try:
            import redis

            r = redis.Redis.from_url(CELERY_BROKER_URL, socket_connect_timeout=1)
            r.ping()
            celery_app.send_task("contextly.ingest_document", args=[document_id, storage_key, url, run_id])
            return "celery"
        except Exception as err:
            log_event("celery.fallback_to_background_tasks", level="warning", error=str(err))
    bg.add_task(ingest_document, document_id=document_id, storage_key=storage_key, url=url, run_id=run_id)
    return "background_tasks"
