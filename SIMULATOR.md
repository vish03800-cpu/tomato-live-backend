# Load simulator (starter plan)

The competition brief suggests 200 orders and 100 moving riders. Before final submission,
add a `scripts/simulate.py` script that:
1. Creates evaluator actors using `/api/eval/actors`.
2. Logs in / uses returned bearer tokens.
3. Sends rider location pings every five seconds.
4. Creates orders with unique Idempotency-Key values.
5. Marks paid orders ACCEPTED then READY and lets Celery dispatch them.
6. Accepts offers and records assignment collisions.

Suggested assertions: every order has at most one assigned rider; each rider's active
orders never exceed capacity; expired offers cannot be accepted.
