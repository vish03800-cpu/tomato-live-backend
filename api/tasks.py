from celery import shared_task
from django.conf import settings
from django.utils import timezone
from .models import DispatchOffer, CustomerOrder
from .services import dispatch_order
from .events import _redis

def wake():
    """Keep the 5 s sweep active for one hour after an order becomes READY."""
    if settings.EVENTS_REDIS_URL:
        _redis().set("dispatch:active", 1, ex=3600)

@shared_task
def dispatch_order_task(order_id):
    return dispatch_order(order_id)
@shared_task
def expire_offers():
    # Skip the database when idle, so the free database can sleep.
    if settings.EVENTS_REDIS_URL and not _redis().exists("dispatch:active"):
        return
    expired=DispatchOffer.objects.filter(status="PENDING",expires_at__lte=timezone.now())
    order_ids=list(expired.values_list("order_id",flat=True).distinct())
    expired.update(status="EXPIRED")
    waiting=CustomerOrder.objects.filter(status="READY",assigned_rider__isnull=True).exclude(offers__status="PENDING")
    order_ids=set(order_ids)|set(waiting.values_list("id",flat=True))
    for oid in order_ids:
        dispatch_order_task.delay(str(oid))
