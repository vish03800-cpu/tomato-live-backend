from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, Restaurant, Rider, CustomerOrder, OrderItem, RiderLocation, DispatchOffer, PaymentEvent
admin.site.register(User,UserAdmin)
for model in [Restaurant,Rider,CustomerOrder,OrderItem,RiderLocation,DispatchOffer,PaymentEvent]:
    admin.site.register(model)
