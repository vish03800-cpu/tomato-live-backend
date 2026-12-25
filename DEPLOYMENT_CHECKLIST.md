# Deployment checklist

- [ ] Create a public GitHub repository after the brief unlock time; push this project.
- [ ] Deploy web service with Dockerfile and managed PostgreSQL + Redis.
- [ ] Set `DJANGO_SECRET_KEY`, `DEBUG=false`, `ALLOWED_HOSTS`, `DATABASE_URL`,
      `REDIS_URL`, `CELERY_BROKER_URL`, `EVAL_ENABLED=true`,
      `PAYMENT_WEBHOOK_SECRET=whsec_aiopen_r2_test`.
- [ ] Run one Celery worker and one Celery beat process.
- [ ] Confirm `/docs/` opens in an incognito window.
- [ ] Test JWT, order idempotency, payment signature, dispatch, offers, SSE.
- [ ] Keep service awake/available through 31 January.
- [ ] Review every module and prepare to explain row locks, capacity checks, late offers,
      webhook signing, and SSE limitations in the 20-minute walkthrough.
