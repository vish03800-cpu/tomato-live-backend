# Architecture

```text
Customer / Restaurant / Rider
          |
     DRF API (JWT) ----> PostgreSQL (orders, offers, latest rider location)
          |                    ^
   Redis (Celery queue)        |
          |                    |
   Celery worker + beat: dispatch, 30 s offer expiry
          |
   Redis Pub/Sub ----> SSE /track ----> Customer
```

## Core data model
- User: role-based identity.
- Restaurant: owner and service coordinates.
- Rider: capacity and availability.
- CustomerOrder: customer, restaurant, status, total, idempotency key, assigned rider.
- OrderItem: product label, quantity, unit price.
- RiderLocation: latest coordinates and timestamp.
- DispatchOffer: rider/order pair, expiry, status.
- PaymentEvent: provider event ID and processing result.

## Important trade-offs
1. **No double assignment:** accept locks the order row, then the rider row (`select_for_update`), and re-checks offer, order and capacity inside one transaction.
2. **Late accept:** an expired or non-pending offer returns 409.
3. **Idempotency:** unique `(customer, idempotency_key)`; payment events are unique by event id.
4. **Locations:** one row per rider, overwritten on each ping, so the table grows with riders, not pings. A bounding box on the `(lat, lng)` index narrows the search. For more scale, move to Redis GEO or PostGIS.
5. **Queue:** READY schedules a Celery task; the request never searches for riders when Redis is configured.
6. **Tracking:** Redis Pub/Sub carries events from web and worker processes to SSE streams. Missed events are not replayed; reconnecting sends a fresh snapshot.
7. **Deployment:** web, worker and beat share one service to stay simple; separate them to scale.
