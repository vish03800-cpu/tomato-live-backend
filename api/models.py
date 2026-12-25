import uuid
from django.db import models
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    ROLE_CHOICES = [(x,x) for x in ("customer","restaurant","rider","admin")]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="customer")

class Restaurant(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="restaurant_profile")
    name = models.CharField(max_length=120)
    lat = models.FloatField(default=12.9716)
    lng = models.FloatField(default=77.5946)

class Rider(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="rider_profile")
    capacity = models.PositiveIntegerField(default=2)
    is_available = models.BooleanField(default=True)

class CustomerOrder(models.Model):
    STATES = [(x,x) for x in ("PLACED","ACCEPTED","READY","PICKED_UP","DELIVERED","CANCELLED")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="orders")
    restaurant = models.ForeignKey(Restaurant, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=STATES, default="PLACED")
    total = models.DecimalField(max_digits=10, decimal_places=2)
    idempotency_key = models.CharField(max_length=128)
    assigned_rider = models.ForeignKey(Rider, null=True, blank=True, on_delete=models.SET_NULL)
    payment_succeeded = models.BooleanField(default=False)
    drop_lat = models.FloatField(null=True, blank=True)
    drop_lng = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer","idempotency_key"], name="uniq_customer_idempotency")]

class OrderItem(models.Model):
    order = models.ForeignKey(CustomerOrder, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

class RiderLocation(models.Model):
    rider = models.OneToOneField(Rider, on_delete=models.CASCADE, related_name="latest_location")
    lat = models.FloatField()
    lng = models.FloatField()
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        indexes = [models.Index(fields=["updated_at"]), models.Index(fields=["lat","lng"])]

class DispatchOffer(models.Model):
    PENDING, ACCEPTED, EXPIRED, REJECTED = "PENDING","ACCEPTED","EXPIRED","REJECTED"
    order = models.ForeignKey(CustomerOrder, on_delete=models.CASCADE, related_name="offers")
    rider = models.ForeignKey(Rider, on_delete=models.CASCADE, related_name="offers")
    status = models.CharField(max_length=12, default=PENDING)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["order","rider"], name="uniq_offer_order_rider")]

class PaymentEvent(models.Model):
    event_id = models.CharField(max_length=128, unique=True)
    order = models.ForeignKey(CustomerOrder, on_delete=models.CASCADE)
    event_type = models.CharField(max_length=80)
    processed_at = models.DateTimeField(auto_now_add=True)
