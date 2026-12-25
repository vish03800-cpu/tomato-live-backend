# Architecture

```text
Customer / Restaurant / Rider
            |
         REST API (DRF + JWT)
            |
     PostgreSQL transaction
       |              |
  Order state      Location latest
       |              |
  Celery queue      Redis GEO (optional extension)
       |
  Dispatch worker ----> Offer table (30s expiry)
       |                         |
  row locks + capacity      Rider accepts offer
       |                         |
       +------> Assignment <-----+
                    |
             Tracking event
                    |
             SSE endpoint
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
1. **Idempotency:** unique `(customer, idempotency_key)` constraint prevents duplicate orders.
2. **Dispatch race safety:** lock order and candidate rider rows using `select_for_update`; re-check order assignment and rider active load inside the transaction.
3. **Late accept:** accept only if offer is pending, not expired, order is still READY, and rider capacity remains. Otherwise return a consistent conflict response.
4. **Offline riders:** location freshness must be within 60 seconds.
5. **Queue:** READY transition schedules Celery task; HTTP request does not search/assign riders.
6. **Tracking:** SSE is simple for one deployable. Multi-instance deployments need Redis Pub/Sub fan-out.
7. **ETA:** baseline uses haversine distance and a configurable average speed; road-aware ETA is a future improvement.
