import hashlib, hmac, json, time, uuid, math
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
from django.db import transaction, IntegrityError, connection
from django.core.exceptions import ValidationError
from django.http import StreamingHttpResponse, JsonResponse
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from .models import User, Restaurant, Rider, CustomerOrder, OrderItem, RiderLocation, DispatchOffer, PaymentEvent
from .serializers import RegisterSerializer, OrderCreateSerializer, StatusSerializer, LocationSerializer, EvalSerializer
from .permissions import IsCustomer, IsRestaurant, IsRider
from .services import transition_order, accept_offer, tracking_info, ACTIVE
from . import support
from .tasks import dispatch_order_task, wake
from .events import Subscription, publish

def can_view(user,o):
    return user.is_staff or user.role=="admin" or o.customer_id==user.id or o.restaurant.user_id==user.id or (o.assigned_rider is not None and o.assigned_rider.user_id==user.id)

def order_json(o):
    return {"id":str(o.id),"status":o.status,"total":str(o.total),
            "assigned_rider_id":o.assigned_rider_id,"payment_succeeded":o.payment_succeeded,
            **tracking_info(o)}

@api_view(["POST"])
@permission_classes([AllowAny])
def register(request):
    s=RegisterSerializer(data=request.data); s.is_valid(raise_exception=True)
    if s.validated_data["role"]=="admin": return Response({"error":{"message":"Cannot self-register admin"}},status=403)
    with transaction.atomic():
        u=s.save()
        if u.role=="rider": Rider.objects.create(user=u)
        if u.role=="restaurant": Restaurant.objects.create(user=u,name=u.username)
    return Response({"id":u.id,"username":u.username,"role":u.role},status=201)

@api_view(["POST"])
@permission_classes([IsCustomer])
def create_order(request):
    key=request.headers.get("Idempotency-Key")
    if not key: return Response({"error":{"message":"Idempotency-Key header required"}},status=400)
    s=OrderCreateSerializer(data=request.data); s.is_valid(raise_exception=True)
    existing=CustomerOrder.objects.filter(customer=request.user,idempotency_key=key).first()
    if existing: return Response(order_json(existing),status=200)
    if not Restaurant.objects.filter(id=s.validated_data["restaurant_id"]).exists():
        return Response({"error":{"message":"Restaurant not found"}},status=404)
    try:
        with transaction.atomic():
            restaurant=Restaurant.objects.get(id=s.validated_data["restaurant_id"])
            items=s.validated_data["items"]
            total=sum((Decimal(x["unit_price"])*x["quantity"] for x in items),Decimal("0"))
            order=CustomerOrder.objects.create(customer=request.user,restaurant=restaurant,total=total,idempotency_key=key,
                drop_lat=s.validated_data.get("drop_lat"),drop_lng=s.validated_data.get("drop_lng"))
            OrderItem.objects.bulk_create([OrderItem(order=order,**x) for x in items])
    except IntegrityError:
        order=CustomerOrder.objects.get(customer=request.user,idempotency_key=key)
    return Response(order_json(order),status=201)

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def update_status(request, order_id):
    s=StatusSerializer(data=request.data); s.is_valid(raise_exception=True)
    try:
        order=CustomerOrder.objects.select_related("restaurant","assigned_rider").get(id=order_id)
        new=s.validated_data["status"]; user=request.user
        allowed=(user.is_staff or user.role=="admin"
            or (user.role=="restaurant" and order.restaurant.user_id==user.id)
            or (user.role=="rider" and order.assigned_rider is not None and order.assigned_rider.user_id==user.id and new in ("PICKED_UP","DELIVERED"))
            or (user.role=="customer" and order.customer_id==user.id and new=="CANCELLED" and order.status in ("PLACED","ACCEPTED")))
        if not allowed: return Response({"error":{"message":"Forbidden"}},status=403)
        with transaction.atomic():
            order=CustomerOrder.objects.select_for_update().get(id=order_id)
            transition_order(order,s.validated_data["status"])
        if order.status=="READY":
            wake()
            dispatch_order_task.delay(str(order.id))
        return Response(order_json(order))
    except CustomerOrder.DoesNotExist: return Response({"error":{"message":"Order not found"}},status=404)
    except ValueError as e: return Response({"error":{"message":str(e)}},status=409)

@api_view(["POST"])
@permission_classes([IsRider])
def rider_location(request, rider_id):
    if not hasattr(request.user,"rider_profile") or request.user.rider_profile.id!=int(rider_id):
        return Response({"error":{"message":"Forbidden"}},status=403)
    s=LocationSerializer(data=request.data); s.is_valid(raise_exception=True)
    RiderLocation.objects.update_or_create(rider_id=rider_id,defaults=s.validated_data)
    for o in CustomerOrder.objects.filter(assigned_rider_id=rider_id,status__in=ACTIVE).select_related("restaurant"):
        publish(o.id,{"type":"location","status":o.status,**tracking_info(o)})
    return Response({"ok":True,"updated_at":timezone.now().isoformat()})

@api_view(["GET"])
@permission_classes([IsRider])
def rider_offers(request, rider_id):
    if request.user.rider_profile.id!=int(rider_id): return Response({"error":{"message":"Forbidden"}},status=403)
    offers=DispatchOffer.objects.filter(rider_id=rider_id,status="PENDING",expires_at__gt=timezone.now())
    return Response({"offers":[{"offer_id":o.id,"order_id":str(o.order_id)} for o in offers]})

@api_view(["POST"])
@permission_classes([IsRider])
def rider_accept(request, rider_id, offer_id):
    if request.user.rider_profile.id!=int(rider_id): return Response({"error":{"message":"Forbidden"}},status=403)
    try:
        order=accept_offer(request.user.rider_profile,offer_id)
        return Response(order_json(order))
    except DispatchOffer.DoesNotExist: return Response({"error":{"message":"Offer not found"}},status=404)
    except ValueError as e: return Response({"error":{"message":str(e)}},status=409)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_order(request, order_id):
    try: order=CustomerOrder.objects.get(id=order_id)
    except CustomerOrder.DoesNotExist: return Response({"error":{"message":"Order not found"}},status=404)
    if not can_view(request.user,order): return Response({"error":{"message":"Forbidden"}},status=403)
    return Response(order_json(order))

def track_order(request, order_id):
    if request.method!="GET": return JsonResponse({"error":{"message":"Method not allowed"}},status=405)
    try: auth=JWTAuthentication().authenticate(request)
    except AuthenticationFailed: auth=None
    if not auth: return JsonResponse({"error":{"message":"Authentication required"}},status=401)
    request.user=auth[0]
    try: order=CustomerOrder.objects.get(id=order_id)
    except CustomerOrder.DoesNotExist: return JsonResponse({"error":{"message":"Order not found"}},status=404)
    if not can_view(request.user,order): return JsonResponse({"error":{"message":"Forbidden"}},status=403)
    sub=Subscription(order_id)
    order.refresh_from_db()
    first=order_json(order)
    connection.close()  # do not hold a database connection while streaming
    def stream():
        try:
            yield "event: snapshot\ndata: "+json.dumps(first)+"\n\n"
            while True:
                event=sub.get(15)
                if event is None: yield ": keep-alive\n\n"; continue
                yield "event: update\ndata: "+json.dumps(event)+"\n\n"
                if event.get("status") in ("DELIVERED","CANCELLED"): break
        finally: sub.close()
    response=StreamingHttpResponse(stream(),content_type="text/event-stream")
    response["Cache-Control"]="no-cache"
    response["X-Accel-Buffering"]="no"
    return response

@api_view(["POST"])
@permission_classes([AllowAny])
def payment_webhook(request):
    raw=request.body
    sig=request.headers.get("X-Signature","")
    try:
        parts=dict(x.split("=",1) for x in sig.split(","))
        ts=parts["t"]; supplied=parts["v1"]
        if abs(time.time()-int(ts))>300: raise ValueError()
        expected=hmac.new(settings.PAYMENT_WEBHOOK_SECRET.encode(),ts.encode()+b"."+raw,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected,supplied): raise ValueError()
        payload=json.loads(raw)
        if payload.get("type")!="payment.succeeded": return Response({"received":True})
        with transaction.atomic():
            order=CustomerOrder.objects.select_for_update().get(id=payload["data"]["order_id"])
            if PaymentEvent.objects.filter(event_id=payload["id"]).exists(): return Response({"received":True,"duplicate":True})
            if Decimal(str(payload["data"]["amount"]))!=order.total: return Response({"error":{"message":"Amount mismatch"}},status=400)
            order.payment_succeeded=True; order.save(update_fields=["payment_succeeded"])
            PaymentEvent.objects.create(event_id=payload["id"],order=order,event_type=payload["type"])
        return Response({"received":True})
    except Exception:
        return Response({"error":{"message":"Invalid signature, payload, replay, or order"}},status=400)

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def support_ask(request):
    question=str(request.data.get("question","")).lower()
    order_id=request.data.get("order_id")
    if not order_id: return Response({"answer":"Please provide your order_id so I can check the live order record."})
    try: order=CustomerOrder.objects.select_related("restaurant","assigned_rider").get(id=order_id)
    except (CustomerOrder.DoesNotExist, ValidationError): return Response({"answer":"I couldn't find an order with that ID."},status=404)
    if not can_view(request.user,order): return Response({"error":{"message":"Forbidden"}},status=403)
    return Response(support.answer(order,question))

@api_view(["POST"])
@permission_classes([AllowAny])
def eval_actors(request):
    if not settings.EVAL_ENABLED: return Response({"error":{"message":"Eval endpoint disabled"}},status=404)
    s=EvalSerializer(data=request.data); s.is_valid(raise_exception=True)
    d=s.validated_data; near=d["near"]; out={"riders":[],"restaurants":[],"customers":[]}
    for i in range(d["riders"]):
        u=User.objects.create_user(username=f"eval_rider_{uuid.uuid4().hex[:8]}",password=None,role="rider")
        r=Rider.objects.create(user=u,capacity=d["rider_capacity"])
        RiderLocation.objects.create(rider=r,lat=float(near["lat"]),lng=float(near["lng"]))
        out["riders"].append({"id":r.id,"token":str(__import__("rest_framework_simplejwt.tokens",fromlist=["RefreshToken"]).RefreshToken.for_user(u).access_token),"capacity":r.capacity})
    for i in range(d["restaurants"]):
        u=User.objects.create_user(username=f"eval_rest_{uuid.uuid4().hex[:8]}",password=None,role="restaurant")
        r=Restaurant.objects.create(user=u,name=f"Eval Restaurant {i+1}",lat=float(near["lat"]),lng=float(near["lng"]))
        out["restaurants"].append({"id":r.id,"token":str(__import__("rest_framework_simplejwt.tokens",fromlist=["RefreshToken"]).RefreshToken.for_user(u).access_token)})
    for i in range(d["customers"]):
        u=User.objects.create_user(username=f"eval_customer_{uuid.uuid4().hex[:8]}",password=None,role="customer")
        out["customers"].append({"id":u.id,"token":str(__import__("rest_framework_simplejwt.tokens",fromlist=["RefreshToken"]).RefreshToken.for_user(u).access_token)})
    return Response(out)
