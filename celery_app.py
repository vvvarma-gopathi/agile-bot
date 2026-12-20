from celery import Celery
from app.core.config import settings


celery_app=Celery(
    "agilebot",
    broker=settings.Broker,
    backend=settings.Backend
)

celery_app.autodiscover_tasks(["app.workers.tasks"])