#!/usr/bin/env bash
# Render runs this on every deploy (Build Command: bash build.sh)
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input

# Optional: load the demo businesses once (set SEED_DEMO=True on Render).
if [ "$SEED_DEMO" = "True" ]; then
  python manage.py seed_demo
fi

# Optional: create a Django admin login (set DJANGO_SUPERUSER_USERNAME, _EMAIL and _PASSWORD).
if [ -n "$DJANGO_SUPERUSER_USERNAME" ]; then
  python manage.py createsuperuser --no-input || echo "Superuser already exists."
fi