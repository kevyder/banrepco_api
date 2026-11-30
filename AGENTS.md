# AGENTS.md

## Run with Docker Compose

- From the repo root, create `.env` from `.env.template` if needed. Set `DATABASE_URL` to a `libsql://...` URL and set `DATABASE_AUTH_TOKEN`. `src/db/db_engine.py` adds the SQLAlchemy dialect prefix and `?secure=true`; Compose does not provision a database.
- Start the API alone with `docker compose up --build banrepco-api`. It runs `alembic upgrade head` before serving with reload on port 3000. The image's default command, `scripts/start.sh`, also migrates before serving `src.main:app`. Alembic revisions live in `src/db/migrations`.
- Start both services with `docker compose up --build`. The scheduler requires `BANREP_WEB_SERVICE_URL` and `INFLATION_WEB_SERVICE_URL` at import time; add the latter manually because it is missing from `.env.template`. The scheduler does not run migrations or wait for the API.
- `src/jobs/scheduler.py` runs TRM daily and the monthly inflation fetch every Friday, both at 00:00 in the container's timezone. Its `/tmp/banrepco_scheduler.lock` is local to each container.
- The Dockerfile copies the entire build context and there is no `.dockerignore`. `.gitignore` does not keep `.env` or other local files out of the image.

## Verify changes

- Full suite: `docker compose -f docker-compose.test.yml run --rm --build banrepco-api-test`
- One test: `docker compose -f docker-compose.test.yml run --rm --build banrepco-api-test uv run --group test pytest tests/v1/test_trm_api.py::test_get_trm_data`
- Tests need no runtime `.env`, external database, or migrations. `pytest.ini` sets the test environment; `tests/conftest.py` creates the schema in in-memory SQLite and overrides the FastAPI session dependency.
- Use `uv` and the checked-in `uv.lock`; the image pins Python 3.13.9. For lint and format checks, use `uv run ruff check .` and `uv run ruff format --check .`. Ruff is configured in `pyproject.toml`; `setup.cfg` contains legacy tool settings.
- When bumping the version in `pyproject.toml`, also update `APP_VERSION` in `src/routes/health.py` and the hard-coded assertions in `tests/test_health.py`.
