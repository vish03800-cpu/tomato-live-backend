from celery import shared_task
from django.utils import timezone
from .models import DispatchOffer, CustomerOrder
from .services import dispatch_order
@shared_task
def dispatch_order_task(order_id):
    return dispatch_order(order_id)
@shared_task
def expire_offers():
    expired=DispatchOffer.objects.filter(status="PENDING",expires_at__lte=timezone.now())
    order_ids=list(expired.values_list("order_id",flat=True).distinct())
    expired.update(status="EXPIRED")
    waiting=CustomerOrder.objects.filter(status="READY",assigned_rider__isnull=True).exclude(offers__status="PENDING")
    order_ids=set(order_ids)|set(waiting.values_list("id",flat=True))
    for oid in order_ids:
        dispatch_order_task.delay(str(oid))
