#!/bin/sh
# Backend container entrypoint: apply migrations and seed the curated port
# dataset before starting the app, so a fresh database is demo-ready. Seeding is
# idempotent; a failure there is non-fatal (the app still starts).
set -e

# Never run with the well-known development secret. If the operator did not
# supply one, generate an ephemeral key for this container (signatures/sessions
# reset on restart). Production still requires an explicit key: settings refuse
# to start in DJANGO_ENV=production without one.
if [ -z "${SECRET_KEY:-}" ] && [ -z "${DJANGO_SECRET_KEY:-}" ]; then
  SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
  export SECRET_KEY
  echo "[entrypoint] no SECRET_KEY provided: generated an ephemeral key for this container"
fi


echo "[entrypoint] applying database migrations..."
python manage.py migrate --noinput

echo "[entrypoint] seeding curated East Coast ports (idempotent)..."
python manage.py seed_ports || echo "[entrypoint] seed_ports skipped/failed (non-fatal)"

echo "[entrypoint] seeding SYNTHETIC representative fleet (idempotent)..."
python manage.py seed_vessels || echo "[entrypoint] seed_vessels skipped/failed (non-fatal)"

echo "[entrypoint] seeding trade lanes / voyage routes (idempotent)..."
python manage.py seed_routes || echo "[entrypoint] seed_routes skipped/failed (non-fatal)"

# Opt-in only: SYNTHETIC freight demo data so the forecast-driven path can be
# shown without a real dataset. Never on by default; rows are labelled
# synthetic and decisions built on them are flagged in the API and UI.
if [ "${SEED_SYNTHETIC_DEMO:-false}" = "true" ]; then
  echo "[entrypoint] seeding SYNTHETIC freight demo data (SEED_SYNTHETIC_DEMO=true)..."
  python manage.py seed_demo_forecasts --synthetic || echo "[entrypoint] seed_demo_forecasts skipped/failed (non-fatal)"
fi

echo "[entrypoint] starting gunicorn..."
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
