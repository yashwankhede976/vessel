# Backend (Django + DRF)

The Vessel backend: Django 5.2 + Django REST Framework. It serves the unified decision endpoint (`POST /api/v1/decision/`) and the analytics engines behind it (recommendations, risk, fix/wait timing, contract strategy, landed/voyage cost, optimization), the data-ingestion framework, alerts, and the grounded AI chat. The `cargo`, `freight` and `weather` areas are not built yet and answer `501`.

## Layout

```
backend/
├── config/            # project config (settings, urls, wsgi, asgi)
├── apps/              # Django apps (bounded contexts)
│   ├── api/           # v1 routers, serializers, errors, throttling
│   ├── catalog/       # ports, berths, vessels, routes, freight observations
│   ├── operations/    # AIS, congestion, weather, forecasts (observed + derived)
│   ├── decisions/     # decision engine and the domain engines it composes
│   ├── ingestion/     # fetch -> normalize -> validate -> persist framework
│   ├── alerts/        # detectors, de-duplicated alerts, scheduler sweep
│   └── health/        # liveness endpoint
├── manage.py
├── requirements.txt       # runtime deps (pinned)
├── requirements-dev.txt   # + test deps
└── pytest.ini
```

Business logic will live in a domain/service layer, with ML and optimization in the separate top-level `ml/` package — see [../docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) §5, §7, §12.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Or from the repo root: `./scripts/dev-backend.sh`.

## Useful commands

```bash
python manage.py seed_ports && python manage.py seed_routes && python manage.py seed_vessels
python manage.py seed_demo_forecasts --synthetic   # opt-in, labelled SYNTHETIC demo data
python manage.py run_scheduler --once              # ingestion sources + alert sweep
python manage.py evaluate_alerts                   # alert sweep only
```

## Python version

Docker uses Python 3.12. The suite is also verified on 3.14. The ML layer is separate and needs 3.13.

## Health check

```
GET /api/v1/health/  ->  {"status": "ok", "service": "vessel-backend", "environment": "development"}
```

## Configuration

All config is environment-driven — no hard-coded credentials. Copy the template and edit it:

```bash
cp .env.example .env   # backend/.env is git-ignored; never commit real secrets
```

Defaults use SQLite so the server starts with no external services. `CACHE_URL` selects the cache that holds rate-limit counters and chat memory (in-memory by default; use a shared backend with several gunicorn workers), and `TRUSTED_PROXY_COUNT` must be set to the real proxy count when running behind one; set `DATABASE_URL` to a PostgreSQL/PostGIS URL for the real stack. In production the backend performs **safe startup validation** (`config/env_validation.py`) and refuses to boot if `SECRET_KEY`, `DATABASE_URL`, `DEBUG`, or `DJANGO_ALLOWED_HOSTS` are missing or insecure.

See [../docs/ENVIRONMENT.md](../docs/ENVIRONMENT.md) for the full variable reference (mandatory vs optional, which APIs need no key, and how missing credentials are handled), and [../docs/DEVELOPMENT_WORKFLOW.md](../docs/DEVELOPMENT_WORKFLOW.md) §12–§13.

## Test

```bash
pip install -r requirements-dev.txt
pytest
```
