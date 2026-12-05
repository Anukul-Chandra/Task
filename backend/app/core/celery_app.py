from dotenv import load_dotenv

load_dotenv()

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "doc_intel_worker",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL.replace("/0", "/1"),
    include=["app.services.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    timezone="UTC",
    enable_utc=True,
)
