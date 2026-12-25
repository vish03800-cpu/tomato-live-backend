# Tomato Live: order dispatch and live tracking backend

Django REST Framework, PostgreSQL, Redis, Celery (worker + beat), JWT, Server-Sent Events.
API docs: `/docs/`. Design: [ARCHITECTURE.md](ARCHITECTURE.md).

## Local setup (Windows, no Redis needed)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```
`CELERY_EAGER=true` runs tasks inside the request for local development only. Offer expiry and
cross-process tracking need `CELERY_EAGER=false` with Redis.

## Production
`sh start.sh` (the Dockerfile default) migrates, creates demo users, starts Celery worker + beat and gunicorn.
Set `DJANGO_SECRET_KEY`, `DEBUG=false`, `ALLOWED_HOSTS`, `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`,
`CELERY_EAGER=false`, `EVAL_ENABLED=true`, `PAYMENT_WEBHOOK_SECRET`, and optionally `ADMIN_PASSWORD`.

## Test logins
| Username | Password | Role |
|---|---|---|
| demo_customer | DemoPass123 | customer |
| demo_restaurant | DemoPass123 | restaurant |
| demo_rider | DemoPass123 | rider |

Get a token from `POST /api/auth/token`.

## Live tracking
`GET /api/orders/{id}/track` with `Authorization: Bearer <token>` returns an SSE stream:
a `snapshot` event, then `update` events (status, offer, assignment, rider location, ETA).
```bash
curl -N -H "Authorization: Bearer $TOKEN" $URL/api/orders/$ID/track
```
It is a plain Django view, so it is not listed in `/docs/`.

## Tests and load simulator
```bash
python manage.py test                        # race tests run only on PostgreSQL
python scripts/simulate.py http://127.0.0.1:8000   # ORDERS and RIDERS env vars
```

## Feature status
| Item | Status |
|---|---|
| M1 auth, roles, validation, errors | Done |
| M2 state machine, idempotency | Done |
| M3 locations, 60 s offline | Done (indexed PostgreSQL latest-row table, not Redis GEO) |
| M4 dispatch, 30 s offers, row locks | Done (expiry checked every 5 s) |
| M5 SSE tracking and ETA | Done (straight-line ETA at 20 km/h) |
| M6 signed, idempotent payment webhook | Done |
| M7 support agent | Done (rule-based tool routing, no LLM) |
| G1 race tests, G2 simulator | Done |
| Bonus: batching, surge, rate limiting | Not implemented |

## Known limits
- An order waits if every nearby rider has already let its offer expire.
- One web process with 32 threads limits the number of open SSE streams.

## AI usage log
- Started from a backend starter project.
- Claude: debugged the Windows WMI startup hang; fixed order access, offer acceptance and retry bugs;
  added live location and ETA, Redis Pub/Sub, support tools, demo users, start script, simulator, tests and docs.
