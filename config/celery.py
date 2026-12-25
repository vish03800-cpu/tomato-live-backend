import os
from celery import Celery
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
app = Celery("tomato_live")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    "expire-offers-every-5-seconds": {
        "task": "api.tasks.expire_offers",
        "schedule": 5.0,
    },
}
