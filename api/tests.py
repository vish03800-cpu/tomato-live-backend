from django.test import TestCase
from django.contrib.auth import get_user_model
from .models import Restaurant, CustomerOrder
from .services import transition_order
from decimal import Decimal
User=get_user_model()
class StateMachineTests(TestCase):
    def setUp(self):
        self.customer=User.objects.create_user(username="c",password="password123",role="customer")
        self.restaurant_user=User.objects.create_user(username="r",password="password123",role="restaurant")
        self.restaurant=Restaurant.objects.create(user=self.restaurant_user,name="Test")
        self.order=CustomerOrder.objects.create(customer=self.customer,restaurant=self.restaurant,total=Decimal("100"),idempotency_key="k")
    def test_cannot_skip_states(self):
        with self.assertRaises(ValueError):
            transition_order(self.order,"READY")
    def test_accept_requires_payment(self):
        with self.assertRaises(ValueError):
            transition_order(self.order,"ACCEPTED")
    def test_legal_transition_after_payment(self):
        self.order.payment_succeeded=True; self.order.save()
        transition_order(self.order,"ACCEPTED")
        self.assertEqual(self.order.status,"ACCEPTED")
