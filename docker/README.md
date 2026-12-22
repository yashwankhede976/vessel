# Docker

Container build and local orchestration for the Vessel_Velquix platform. Frontend and backend build into **separate images** so they can be deployed independently (the SPA as a static site behind nginx/CDN; the backend as a WSGI service).

## Files

```
docker/
├── backend.Dockerfile    # Django + DRF, served by gunicorn
├── frontend.Dockerfile   # React/Vite build -> static files served by nginx
├── nginx.conf            # SPA routing + security headers for the frontend image
├── docker-compose.yml    # db (PostGIS) + backend + frontend (+ opt-in scheduler)
└── .env.example          # template for docker/.env (empty values only)
```

All build contexts are the **repository root**.

## Build images separately (independent deployment)

```bash
# Backend
docker build -f docker/backend.Dockerfile -t vessel-backend .

# Frontend (API URL baked in at build time)
docker build -f docker/frontend.Dockerfile \
  --build-arg VITE_API_BASE_URL=https://api.example.com/api/v1 \
  -t vessel-frontend .
```

## Run everything locally

```bash
./scripts/docker-up.sh
```

The first run creates `docker/.env` with a randomly generated Postgres password and
Django secret (mode 600, git-ignored, never printed), then builds and starts the stack
in the background. Later runs reuse it, so the password keeps matching the database volume.

| Service | URL |
|---|---|
| Frontend | http://localhost:8080 |
| Backend health | http://localhost:8000/api/v1/health/ |
| API docs | http://localhost:8000/api/v1/docs/ |
| Postgres/PostGIS | localhost:5432 (loopback only) |

All published ports are bound to `127.0.0.1`.

```bash
dc="docker compose -f docker/docker-compose.yml --env-file docker/.env"
$dc ps                       # status and health
$dc logs -f backend          # follow the API log
$dc down                     # stop (keeps the database volume)
$dc down -v                  # stop and DELETE the database volume
./scripts/docker-up.sh --profile scheduler   # also run the ingestion + alert scheduler
```

Optional: load clearly-labelled SYNTHETIC freight demo data by setting
`SEED_SYNTHETIC_DEMO=true` in `docker/.env` and restarting the backend.

> On Apple Silicon the PostGIS image is `linux/amd64`, so Docker runs it under
> emulation. It works but starts slower; the application images are native.

## Configuration & secrets

Secrets come from `docker/.env` (see `docker/.env.example`). `POSTGRES_PASSWORD` and
`DJANGO_SECRET_KEY` are **required** and have no default, so the stack cannot start with
a well-known credential. Optional provider keys (for example `OPENAI_API_KEY`) go in the
same file; they are passed to the API container only, never to the frontend.

- `docker/.env` is git-ignored. **Never commit it.**
- `.dockerignore` keeps every `.env*` file (except `.env.example`), keys, databases and
  model files out of the build context, so they cannot end up in an image layer.
- The backend runs as an unprivileged user.
- A dedicated Compose project name (`vessel_velquix`) keeps this stack's containers and
  volume separate from any older stack started from this directory.

Production uses the platform's secret store and real values, with `DJANGO_ENV=production`
(which refuses to start with weak settings). See
[../docs/DEVELOPMENT_WORKFLOW.md](../docs/DEVELOPMENT_WORKFLOW.md) §12-§13.
