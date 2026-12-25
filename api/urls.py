from django.urls import path
from . import views
urlpatterns = [
 path("auth/register",views.register),
 path("orders",views.create_order),
 path("orders/<uuid:order_id>/status",views.update_status),
 path("orders/<uuid:order_id>",views.get_order),
 path("orders/<uuid:order_id>/track",views.track_order),
 path("riders/<int:rider_id>/location",views.rider_location),
 path("riders/<int:rider_id>/offers",views.rider_offers),
 path("riders/<int:rider_id>/offers/<int:offer_id>/accept",views.rider_accept),
 path("payments/webhook",views.payment_webhook),
 path("support/ask",views.support_ask),
 path("eval/actors",views.eval_actors),
]
