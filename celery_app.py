from celery import Celery
from app.core.config import settings


celery_app = Celery(
    "agilebot",
    broker=settings.Broker,
    backend=settings.Backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_acks_late=True,
    # fail fast (instead of hanging the API request) when the broker is down
    broker_connection_timeout=2,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
    task_publish_retry_policy={"max_retries": 1, "interval_start": 0,
                               "interval_step": 0.2, "interval_max": 0.5},
)
