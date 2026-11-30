# AGENTS.md

## Run with Docker Compose

- From the repo root, create `.env` from `.env.template` if needed. Compose provisions PostgreSQL 16 with the persistent `postgres_data` volume; `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` default to `banrepco`, and `POSTGRES_PORT` defaults to `5432` on localhost. These are development credentials; change them for other uses. Initialization values only apply to an empty volume.
- Compose sets `DATABASE_URL` for the API and scheduler to `postgresql+psycopg://<user>:<password>@postgres:5432/<db>`, overriding any value from `.env`. `POSTGRES_DATABASE_URL` optionally overrides the constructed URL for both services. Use URL-safe credentials or a URL override with percent-encoded credentials. Local processes instead set `DATABASE_URL` directly, using `localhost` and the host port.
- Start the API alone with `docker compose up --build banrepco-api`. PostgreSQL must become healthy before the API runs `alembic upgrade head` and serves with reload on port 3000. The image's default command, `scripts/start.sh`, also migrates before serving `src.main:app`. Alembic revisions live in `src/db/migrations`; migrations do not import legacy data.
- Start both services with `docker compose up --build`. Set `BANREP_WEB_SERVICE_URL` and `INFLATION_WEB_SERVICE_URL` for the scheduler. It waits for the API health check, which follows migrations and checks the database; the scheduler does not run migrations itself.
- `src/jobs/scheduler.py` runs TRM daily and the monthly inflation fetch every Friday, both at 00:00 in the container's timezone. Its `/tmp/banrepco_scheduler.lock` is local to each container.
- `.dockerignore` excludes `.env`, private keys, Git history and common caches from the build context. Development bind mounts still expose the repository, including local secrets, to the containers.
- Seed missing TRM and inflation records directly from the CSV files using the commands in `README.md`; pause the scheduler during imports to avoid concurrent writes.

## Verify changes

- Full suite: `docker compose -f docker-compose.test.yml run --rm --build banrepco-api-test`
- One test: `docker compose -f docker-compose.test.yml run --rm --build banrepco-api-test uv run --group test pytest tests/v1/test_trm_api.py::test_get_trm_data`
- The default tests use in-memory SQLite. PostgreSQL integration tests are skipped unless `POSTGRES_TEST_DATABASE_URL` points to a dedicated PostgreSQL test database; see `tests/integration/README.md` for isolation and setup.
- Use `uv` and the checked-in `uv.lock`; the image pins Python 3.13.9. For lint and format checks, use `uv run ruff check .` and `uv run ruff format --check .`. Ruff is configured in `pyproject.toml`; `setup.cfg` contains legacy tool settings.
- When bumping the version in `pyproject.toml`, also update `APP_VERSION` in `src/routes/health.py` and the hard-coded assertions in `tests/test_health.py`.
