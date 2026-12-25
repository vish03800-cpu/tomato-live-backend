# Tomato Live — Order Dispatch & Tracking Backend

A Django REST Framework backend prototype for order lifecycle, payment webhooks,
rider location ingestion, asynchronous dispatch, SSE tracking, and grounded support.

## Stack
- Python 3.12, Django 5, Django REST Framework
- PostgreSQL (SQLite fallback for local quick start)
- Redis + Celery for asynchronous dispatch and offer expiry
- JWT authentication (SimpleJWT)
- Server-Sent Events (SSE) for order tracking
- drf-spectacular OpenAPI docs at `/docs/`

## Quick start (local)
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env   # Windows; use cp on macOS/Linux
python manage.py makemigrations api
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Open `http://127.0.0.1:8000/docs/`.

For async dispatch, start Redis and run in separate terminals:
```bash
celery -A config worker -l info
celery -A config beat -l info
```
Docker Compose starts PostgreSQL and Redis:
```bash
docker compose up -d db redis
```

## Environment
See `.env.example`. Set `EVAL_ENABLED=true` for evaluator actor creation.
Set `PAYMENT_WEBHOOK_SECRET=whsec_aiopen_r2_test` in the deployment environment.

## API overview
- `POST /api/orders` — customer creates an idempotent order (requires `Idempotency-Key`)
- `POST /api/orders/{id}/status` — restaurant/admin state transition
- `POST /api/riders/{id}/location` — rider GPS ping
- `GET /api/riders/{id}/offers` — rider's pending offers
- `POST /api/riders/{id}/offers/{offer_id}/accept` — accept offer
- `GET /api/orders/{id}` — order details
- `GET /api/orders/{id}/track` — SSE stream
- `POST /api/payments/webhook` — signed payment event
- `POST /api/support/ask` — tool-grounded order support
- `POST /api/eval/actors` — evaluator-only actor creation
- `/docs/` — OpenAPI UI

## Test accounts
Create users through Django admin or `/api/auth/register`. Registration accepts
`role` in `customer`, `restaurant`, `rider`; never trust a client-supplied role
for privileged operations in a real production deployment. The eval endpoint
creates test actors only when `EVAL_ENABLED=true`.

## Design notes
- Dispatch is enqueued after an order transitions to READY; it is not run in the HTTP request.
- Dispatch locks the order row and candidate rider rows in a database transaction.
- Rider capacity is enforced with an active-order count under row locks.
- Offers expire after 30 seconds; a later worker attempts the next eligible rider.
- Rider pings update the latest location row; riders silent for 60 seconds are excluded.
- Payment webhook signatures use HMAC-SHA256 over `timestamp.raw_body`, with a 5-minute
  tolerance and event-ID deduplication.
- Support answers call server-side order lookup tools and derive responses only from DB data.

## Limitations / production hardening
This is a competition-ready baseline, not a claim of production certification. Before
submission, run the tests, deploy with managed PostgreSQL/Redis, verify SSE through the
chosen host/proxy, configure HTTPS, and add load tests. The in-memory event broadcaster
is process-local; use Redis Pub/Sub for multi-worker production SSE fan-out. ETA is a
straight-line estimate and should be replaced with a routing provider for real roads.
