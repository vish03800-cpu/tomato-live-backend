import math
from datetime import timedelta
from django.db import transaction
from django.db.models import Count, Q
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
ACTIVE = ["ACCEPTED","READY","PICKED_UP"]
RADIUS_KM = 10
SPEED_KMPH = 20

def live_location(rider_id):
    """Rider's last ping, or None if silent for 60 seconds (offline)."""
    return RiderLocation.objects.filter(rider_id=rider_id, updated_at__gte=timezone.now()-timedelta(seconds=60)).first()

def tracking_info(order):
    loc = live_location(order.assigned_rider_id) if order.assigned_rider_id else None
    if not loc or order.status in ("DELIVERED","CANCELLED"):
        return {"rider_location":None,"eta_minutes":None}
    shop = order.restaurant
    drop = (order.drop_lat, order.drop_lng) if order.drop_lat is not None else (shop.lat, shop.lng)
    if order.status == "PICKED_UP":
        km = distance_km(loc.lat,loc.lng,*drop)
    else:
        km = distance_km(loc.lat,loc.lng,shop.lat,shop.lng) + distance_km(shop.lat,shop.lng,*drop)
    return {"rider_location":{"lat":loc.lat,"lng":loc.lng},"eta_minutes":max(1,math.ceil(km/SPEED_KMPH*60))}

def nearby_riders(restaurant):
    """Online, free riders within the radius, nearest first. The box filter uses the (lat,lng) index."""
    dlat = RADIUS_KM/111
    dlng = dlat/max(math.cos(math.radians(restaurant.lat)),0.01)
    now = timezone.now()
    locs = (RiderLocation.objects.filter(updated_at__gte=now-timedelta(seconds=60), rider__is_available=True,
                lat__range=(restaurant.lat-dlat, restaurant.lat+dlat),
                lng__range=(restaurant.lng-dlng, restaurant.lng+dlng))
            .select_related("rider")
            .annotate(active=Count("rider__customerorder", distinct=True,
                          filter=Q(rider__customerorder__status__in=ACTIVE)),
                      waiting=Count("rider__offers", distinct=True,
                          filter=Q(rider__offers__status="PENDING", rider__offers__expires_at__gt=now))))
    found = [(distance_km(l.lat,l.lng,restaurant.lat,restaurant.lng), l.rider) for l in locs
             if l.active + l.waiting < l.rider.capacity]
    return [rider for d,rider in sorted(found, key=lambda x:x[0]) if d <= RADIUS_KM]

@transaction.atomic
def dispatch_order(order_id):
    order = CustomerOrder.objects.select_for_update().get(id=order_id)
    if order.status != "READY" or order.assigned_rider_id:
        return None
    now = timezone.now()
    if order.offers.filter(status="PENDING", expires_at__gt=now).exists():
        return None  # one live offer per order
    already = set(order.offers.values_list("rider_id", flat=True))
    for rider in nearby_riders(order.restaurant):
        if rider.id in already: continue
        offer = DispatchOffer.objects.create(order=order,rider=rider,expires_at=now+timedelta(seconds=30))
        publish(order.id, {"type":"offer_created","offer_id":offer.id})
        return offer.id
    return None

@transaction.atomic
def accept_offer(rider, offer_id):
    order_id = DispatchOffer.objects.values_list("order_id",flat=True).get(id=offer_id,rider=rider)
    # Lock order, then rider: parallel accepts wait here.
    order = CustomerOrder.objects.select_for_update().get(id=order_id)
    rider = Rider.objects.select_for_update().get(pk=rider.pk)
    offer = DispatchOffer.objects.get(id=offer_id)
    if offer.status != "PENDING" or offer.expires_at <= timezone.now():
        raise ValueError("Offer expired or no longer pending.")
    if order.status != "READY" or order.assigned_rider_id:
        raise ValueError("Order is no longer available.")
    if CustomerOrder.objects.filter(assigned_rider=rider,status__in=ACTIVE).count() >= rider.capacity:
        raise ValueError("Rider capacity reached.")
    order.assigned_rider = rider
    order.save(update_fields=["assigned_rider","updated_at"])
    offer.status = "ACCEPTED"; offer.save(update_fields=["status"])
    DispatchOffer.objects.filter(order=order,status="PENDING").update(status="REJECTED")
    publish(order.id, {"type":"assigned","rider_id":rider.id,"status":order.status,**tracking_info(order)})
    return order
