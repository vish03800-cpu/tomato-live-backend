#!/bin/sh
set -e
python manage.py migrate --noinput
python manage.py seed_demo
celery -A config worker -B -l warning --concurrency 2 &
exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --worker-class gthread --workers 1 --threads 32 --timeout 120
