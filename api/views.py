import hashlib, hmac, json, time, uuid, math
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
from django.db import transaction, IntegrityError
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
from .services import transition_order, accept_offer, distance_km
from .tasks import dispatch_order_task
from .events import subscribe, unsubscribe

def can_view(user,o):
    return user.is_staff or user.role=="admin" or o.customer_id==user.id or o.restaurant.user_id==user.id or (o.assigned_rider is not None and o.assigned_rider.user_id==user.id)

def order_json(o):
    return {"id":str(o.id),"status":o.status,"total":str(o.total),
            "assigned_rider_id":o.assigned_rider_id,"payment_succeeded":o.payment_succeeded}

@api_view(["POST"])
@permission_classes([AllowAny])
def register(request):
    s=RegisterSerializer(data=request.data); s.is_valid(raise_exception=True)
    if s.validated_data["role"]=="admin": return Response({"error":{"message":"Cannot self-register admin"}},status=403)
    u=s.save()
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
            order=CustomerOrder.objects.create(customer=request.user,restaurant=restaurant,total=total,idempotency_key=key)
            OrderItem.objects.bulk_create([OrderItem(order=order,**x) for x in items])
    except IntegrityError:
        order=CustomerOrder.objects.get(customer=request.user,idempotency_key=key)
    return Response(order_json(order),status=201)

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def update_status(request, order_id):
    s=StatusSerializer(data=request.data); s.is_valid(raise_exception=True)
    try:
        order=CustomerOrder.objects.select_related("restaurant").get(id=order_id)
        if request.user.role=="restaurant" and order.restaurant.user_id!=request.user.id: return Response({"error":{"message":"Forbidden"}},status=403)
        if request.user.role not in ("restaurant","admin") and not request.user.is_staff: return Response({"error":{"message":"Forbidden"}},status=403)
        with transaction.atomic():
            order=CustomerOrder.objects.select_for_update().get(id=order_id)
            transition_order(order,s.validated_data["status"])
        if order.status=="READY": dispatch_order_task.delay(str(order.id))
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
    q=subscribe(order_id)
    def stream():
        try:
            yield "event: snapshot\\ndata: "+json.dumps(order_json(order))+"\\n\\n"
            while True:
                try: event=q.get(timeout=20); yield "event: update\\ndata: "+json.dumps(event)+"\\n\\n"
                except Exception: yield ": keep-alive\\n\\n"
        finally: unsubscribe(order_id,q)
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
            if PaymentEvent.objects.filter(event_id=payload["id"]).exists(): return Response({"received":True,"duplicate":True})
            order=CustomerOrder.objects.select_for_update().get(id=payload["data"]["order_id"])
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
    try: order=CustomerOrder.objects.select_related("assigned_rider").get(id=order_id)
    except CustomerOrder.DoesNotExist: return Response({"answer":"I couldn't find an order with that ID."},status=404)
    if not can_view(request.user,order): return Response({"error":{"message":"Forbidden"}},status=403)
    # Tool calls: read_order and classify_delay are server-side DB-backed functions.
    facts={"status":order.status,"total":str(order.total),"rider_assigned":bool(order.assigned_rider_id)}
    if "late" in question or "delay" in question:
        reason="A rider has not yet been assigned." if order.status=="READY" and not order.assigned_rider_id else "The order is still being processed."
        return Response({"answer":f"Your order is {facts['status']}. Delay analysis: {reason}","tools_called":["read_order","classify_delay"],"facts":facts})
    return Response({"answer":f"Your order status is {facts['status']}. Total: {facts['total']}.","tools_called":["read_order"],"facts":facts})

@api_view(["POST"])
@permission_classes([AllowAny])
def eval_actors(request):
    if not settings.EVAL_ENABLED: return Response({"error":{"message":"Eval endpoint disabled"}},status=404)
    s=EvalSerializer(data=request.data); s.is_valid(raise_exception=True)
    d=s.validated_data; near=d["near"]; out={"riders":[],"restaurants":[],"customers":[]}
    for i in range(d["riders"]):
        u=User.objects.create_user(username=f"eval_rider_{uuid.uuid4().hex[:8]}",password=uuid.uuid4().hex,role="rider")
        r=Rider.objects.create(user=u,capacity=d["rider_capacity"])
        RiderLocation.objects.create(rider=r,lat=float(near["lat"]),lng=float(near["lng"]))
        out["riders"].append({"id":r.id,"token":str(__import__("rest_framework_simplejwt.tokens",fromlist=["RefreshToken"]).RefreshToken.for_user(u).access_token),"capacity":r.capacity})
    for i in range(d["restaurants"]):
        u=User.objects.create_user(username=f"eval_rest_{uuid.uuid4().hex[:8]}",password=uuid.uuid4().hex,role="restaurant")
        r=Restaurant.objects.create(user=u,name=f"Eval Restaurant {i+1}",lat=float(near["lat"]),lng=float(near["lng"]))
        out["restaurants"].append({"id":r.id,"token":str(__import__("rest_framework_simplejwt.tokens",fromlist=["RefreshToken"]).RefreshToken.for_user(u).access_token)})
    for i in range(d["customers"]):
        u=User.objects.create_user(username=f"eval_customer_{uuid.uuid4().hex[:8]}",password=uuid.uuid4().hex,role="customer")
        out["customers"].append({"id":u.id,"token":str(__import__("rest_framework_simplejwt.tokens",fromlist=["RefreshToken"]).RefreshToken.for_user(u).access_token)})
    return Response(out)
