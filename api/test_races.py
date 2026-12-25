import threading, unittest
from datetime import timedelta
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone
from .models import User, Restaurant, Rider, CustomerOrder, DispatchOffer
from .services import accept_offer

@unittest.skipUnless(connection.vendor=="postgresql","row locks need PostgreSQL")
class DispatchRaceTests(TransactionTestCase):
    def setUp(self):
        self.customer=User.objects.create_user(username="c",role="customer")
        self.shop=Restaurant.objects.create(user=User.objects.create_user(username="s",role="restaurant"),name="S")
    def rider(self,name,capacity=2):
        return Rider.objects.create(user=User.objects.create_user(username=name,role="rider"),capacity=capacity)
    def order(self,key):
        return CustomerOrder.objects.create(customer=self.customer,restaurant=self.shop,total=1,status="READY",idempotency_key=key)
    def offer(self,order,rider):
        return DispatchOffer.objects.create(order=order,rider=rider,expires_at=timezone.now()+timedelta(seconds=30))
    def race(self,pairs):
        barrier=threading.Barrier(len(pairs)); wins=[]
        def run(rider,offer):
            try:
                barrier.wait(); accept_offer(rider,offer.id); wins.append(1)
            except ValueError: pass
            finally: connection.close()
        threads=[threading.Thread(target=run,args=p) for p in pairs]
        for t in threads: t.start()
        for t in threads: t.join()
        return len(wins)
    def test_one_order_one_rider(self):
        order=self.order("a")
        pairs=[(r,self.offer(order,r)) for r in (self.rider(f"r{i}") for i in range(8))]
        self.assertEqual(self.race(pairs),1)
    def test_capacity_not_exceeded(self):
        rider=self.rider("r",capacity=2)
        pairs=[(rider,self.offer(self.order(str(i)),rider)) for i in range(8)]
        self.assertEqual(self.race(pairs),2)
