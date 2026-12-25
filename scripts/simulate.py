"""Load test: python scripts/simulate.py http://127.0.0.1:8000
Server needs EVAL_ENABLED=true, Redis and a Celery worker with beat."""
import hashlib, hmac, json, os, sys, threading, time, urllib.request, uuid
from concurrent.futures import ThreadPoolExecutor

BASE = sys.argv[1].rstrip("/")
SECRET = os.getenv("PAYMENT_WEBHOOK_SECRET","whsec_aiopen_r2_test")
ORDERS, RIDERS = int(os.getenv("ORDERS",200)), int(os.getenv("RIDERS",100))
NEAR = {"lat":12.9716,"lng":77.5946}

def call(method, path, body=None, token=None, headers=None):
    req = urllib.request.Request(BASE+path, data=body.encode() if isinstance(body,str) else (json.dumps(body).encode() if body else None), method=method)
    req.add_header("Content-Type","application/json")
    if token: req.add_header("Authorization","Bearer "+token)
    for k,v in (headers or {}).items(): req.add_header(k,v)
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, {}

actors = call("POST","/api/eval/actors",{"riders":RIDERS,"restaurants":5,"customers":10,"near":NEAR,"rider_capacity":2})[1]
riders, shops, customers = actors["riders"], actors["restaurants"], actors["customers"]
stop = threading.Event(); assigned = {}; lock = threading.Lock()

def rider_loop(r):
    while not stop.is_set():
        call("POST",f"/api/riders/{r['id']}/location",NEAR,r["token"])
        for o in call("GET",f"/api/riders/{r['id']}/offers",token=r["token"])[1].get("offers",[]):
            if call("POST",f"/api/riders/{r['id']}/offers/{o['offer_id']}/accept",{},r["token"])[0]==200:
                with lock: assigned.setdefault(o["order_id"],[]).append(r["id"])
        stop.wait(5)

def place(i):
    shop, cust = shops[i%len(shops)], customers[i%len(customers)]
    order = call("POST","/api/orders",{"restaurant_id":shop["id"],"items":[{"name":"Meal","quantity":1,"unit_price":"100"}]},
                 cust["token"],{"Idempotency-Key":str(uuid.uuid4())})[1]
    raw = json.dumps({"id":str(uuid.uuid4()),"type":"payment.succeeded","data":{"order_id":order["id"],"amount":order["total"]}})
    ts = str(int(time.time()))
    sig = hmac.new(SECRET.encode(),(ts+"."+raw).encode(),hashlib.sha256).hexdigest()
    call("POST","/api/payments/webhook",raw,headers={"X-Signature":f"t={ts},v1={sig}"})
    for status in ("ACCEPTED","READY"):
        call("POST",f"/api/orders/{order['id']}/status",{"status":status},shop["token"])

threads = [threading.Thread(target=rider_loop,args=(r,),daemon=True) for r in riders]
for t in threads: t.start()
with ThreadPoolExecutor(20) as pool: list(pool.map(place, range(ORDERS)))
time.sleep(60); stop.set()
for t in threads: t.join(timeout=10)
per_rider = {}
for ids in assigned.values():
    for i in ids: per_rider[i] = per_rider.get(i,0)+1
print("assigned orders:", len(assigned), "of", ORDERS)
print("double assignments:", sum(len(v)>1 for v in assigned.values()))
print("riders over capacity:", sum(n>2 for n in per_rider.values()))
