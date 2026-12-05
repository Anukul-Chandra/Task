#!/bin/bash
set -e

celery -A app.core.celery_app.celery_app worker --loglevel=info --pool=solo &
exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}
