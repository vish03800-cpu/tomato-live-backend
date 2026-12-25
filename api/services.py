import math
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import CustomerOrder, Rider, RiderLocation, DispatchOffer
from .events import publish

LEGAL = {
 "PLACED":{"ACCEPTED","CANCELLED"},
 "ACCEPTED":{"READY","CANCELLED"},
 "READY":{"PICKED_UP","CANCELLED"},
 "PICKED_UP":{"DELIVERED"},
 "DELIVERED":set(), "CANCELLED":set()
}
def distance_km(a_lat,a_lng,b_lat,b_lng):
    r=6371
    p1,p2=math.radians(a_lat),math.radians(b_lat)
    dp=math.radians(b_lat-a_lat); dl=math.radians(b_lng-a_lng)
    x=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(x))
def transition_order(order, new_status):
    if new_status not in LEGAL.get(order.status,set()):
        raise ValueError(f"Illegal transition {order.status} -> {new_status}")
    if new_status == "ACCEPTED" and not order.payment_succeeded:
        raise ValueError("Payment must succeed before order acceptance.")
    order.status=new_status
    order.save(update_fields=["status","updated_at"])
    publish(order.id, {"type":"status","status":new_status})
    return order
@transaction.atomic
def dispatch_order(order_id):
    order=CustomerOrder.objects.select_for_update().get(id=order_id)
    if order.status!="READY" or order.assigned_rider_id:
        return None
    now=timezone.now()
    locs=RiderLocation.objects.filter(updated_at__gte=now-timedelta(seconds=60))
    candidates=[]
    for loc in locs.select_related("rider"):
        rider=Rider.objects.select_for_update().get(pk=loc.rider_id)
        active=CustomerOrder.objects.filter(assigned_rider=rider,status__in=["ACCEPTED","READY","PICKED_UP"]).count()
        if rider.is_available and active < rider.capacity:
            restaurant=order.restaurant
            d=distance_km(loc.lat,loc.lng,restaurant.lat,restaurant.lng)
            if d<=10: candidates.append((d,rider))
    candidates.sort(key=lambda x:x[0])
    already=set(order.offers.values_list("rider_id",flat=True))
    for _,rider in candidates:
        if rider.id in already: continue
        offer=DispatchOffer.objects.create(order=order,rider=rider,expires_at=now+timedelta(seconds=30))
        publish(order.id, {"type":"offer_created","offer_id":offer.id})
        return offer.id
    return None
@transaction.atomic
def accept_offer(rider, offer_id):
    offer=DispatchOffer.objects.select_for_update().select_related("order").get(id=offer_id,rider=rider)
    order=CustomerOrder.objects.select_for_update().get(id=offer.order_id)
    if offer.status!="PENDING" or offer.expires_at<=timezone.now():
        offer.status="EXPIRED"; offer.save(update_fields=["status"])
        raise ValueError("Offer expired or no longer pending.")
    if order.status!="READY" or order.assigned_rider_id:
        raise ValueError("Order is no longer available.")
    rider=Rider.objects.select_for_update().get(pk=rider.pk)
    active=CustomerOrder.objects.filter(assigned_rider=rider,status__in=["ACCEPTED","READY","PICKED_UP"]).count()
    if active>=rider.capacity: raise ValueError("Rider capacity reached.")
    order.assigned_rider=rider
    order.save(update_fields=["assigned_rider","updated_at"])
    offer.status="ACCEPTED"; offer.save(update_fields=["status"])
    DispatchOffer.objects.filter(order=order,status="PENDING").exclude(id=offer.id).update(status="REJECTED")
    publish(order.id, {"type":"assigned","rider_id":rider.id,"status":order.status})
    return order
