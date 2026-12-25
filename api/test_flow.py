import hmac,hashlib,json,time
from unittest.mock import patch
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from .services import dispatch_order

@override_settings(EVAL_ENABLED=True, PAYMENT_WEBHOOK_SECRET="s")
class OrderFlowTests(TestCase):
    def client_for(self, token=None):
        c=APIClient()
        if token: c.credentials(HTTP_AUTHORIZATION="Bearer "+token)
        return c
    def test_full_flow(self):
        a=self.client_for().post("/api/eval/actors",{"riders":1,"restaurants":1,"customers":2,"near":{"lat":12.97,"lng":77.59}},format="json").json()
        rider,rest=a["riders"][0],a["restaurants"][0]
        cust,other=[self.client_for(x["token"]) for x in a["customers"]]
        rc,rs=self.client_for(rider["token"]),self.client_for(rest["token"])
        body={"restaurant_id":rest["id"],"items":[{"name":"Dosa","quantity":2,"unit_price":"50"}]}
        o=cust.post("/api/orders",body,format="json",HTTP_IDEMPOTENCY_KEY="k1").json()
        again=cust.post("/api/orders",body,format="json",HTTP_IDEMPOTENCY_KEY="k1").json()
        self.assertEqual(o["id"],again["id"])
        url="/api/orders/"+o["id"]
        raw=json.dumps({"id":"e1","type":"payment.succeeded","data":{"order_id":o["id"],"amount":"100"}})
        ts=str(int(time.time()))
        sig=hmac.new(b"s",(ts+"."+raw).encode(),hashlib.sha256).hexdigest()
        r=APIClient().post("/api/payments/webhook",raw,content_type="application/json",HTTP_X_SIGNATURE=f"t={ts},v1={sig}")
        self.assertEqual(r.status_code,200)
        with patch("api.views.dispatch_order_task.delay") as delay:
            for st in ("ACCEPTED","READY"):
                self.assertEqual(rs.post(url+"/status",{"status":st},format="json").status_code,200)
        delay.assert_called_once()
        offer=dispatch_order(o["id"])
        r=rc.post(f"/api/riders/{rider['id']}/offers/{offer}/accept")
        self.assertEqual((r.status_code,r.json()["status"]),(200,"READY"))
        self.assertEqual(rs.post(url+"/status",{"status":"PICKED_UP"},format="json").status_code,200)
        self.assertEqual(other.get(url).status_code,403)
        r=cust.get(url+"/track",HTTP_ACCEPT="text/event-stream")
        self.assertEqual(r.status_code,200)
        self.assertEqual(APIClient().get(url+"/track").status_code,401)
