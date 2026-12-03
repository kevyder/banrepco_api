# BanRepCo API

A FastAPI-based API enabling access to Bank of the Republic of Colombia (BanRep) data, such as inflation rates.

---

## Quickstart: Local and Container Usage

### Requirements

- Python **3.15.2** and **uv 0.13.12** (versions used for local development and CI)
- Docker (optional, for container-based dev/test)

### 1. Environment Variables
For Compose, copy the template if you do not already have an `.env`:
```bash
cp .env.template .env
```
Edit it as needed:

| Variable | Default | Purpose |
| --- | --- | --- |
| `POSTGRES_USER` | `banrepco` | PostgreSQL user |
| `POSTGRES_PASSWORD` | `banrepco` | PostgreSQL password; change outside local development |
| `POSTGRES_DB` | `banrepco` | PostgreSQL database |
| `POSTGRES_PORT` | `5432` | Host port, bound to `127.0.0.1`; containers always use port `5432` |
| `POSTGRES_DATABASE_URL` | unset | Optional SQLAlchemy URL override for the API container |

Compose constructs `postgresql+psycopg://<user>:<password>@postgres:5432/<db>`
from the PostgreSQL variables and explicitly supplies it to the API container
as `DATABASE_URL`, overriding the value in `.env`. To override the constructed URL, use
`POSTGRES_DATABASE_URL`, not `DATABASE_URL`; the URL must be reachable from
the API container. Use URL-safe user, password and database values for the
constructed URL. For credentials with reserved URL characters, use a
`POSTGRES_DATABASE_URL` with percent-encoded credentials while keeping the
raw password in `POSTGRES_PASSWORD`.

For a process running on the host rather than in Compose, set `DATABASE_URL`
directly, for example
`postgresql+psycopg://banrepco:banrepco@localhost:5432/banrepco` (replace
the port and credentials as appropriate). The `postgres` hostname only works
inside the Compose network.

### 2. Dependency Installation

**Canonical local (bare metal) install:**
```bash
# Ensure uv is installed (see https://github.com/astral-sh/uv)
pip install uv
# Install runtime and dev dependencies as specified in uv.lock
uv sync --all
```
**IMPORTANT:**
- Do **not** use Poetry for dependency management (even if present in some files/instructions). All official tooling, CI, and containers rely on **uv** and the checked-in `uv.lock`.
- Mixing Poetry and uv commands or files will break environments.

### 3. Database Migrations
With PostgreSQL running and `DATABASE_URL` set for the host, run migrations
before starting the app locally:
```bash
uv run alembic upgrade head
```
Compose runs the migrations automatically on API startup. Migrations create
the schema; they do **not** populate the TRM or inflation tables.

### Import historical data

After the PostgreSQL API is running, ensure no concurrent database writers
(such as n8n workflows or other import runs) are active, then load both CSV files:

```bash
docker compose exec -T banrepco-api python -m src.db.scripts.populate_trm
docker compose exec -T banrepco-api python -m src.db.scripts.populate_inflation
```

The importers insert only missing dates or months and leave existing records
intact; do not run them concurrently with other writers, including n8n, as
concurrent imports are not safe. Existing IDs and values
are preserved, and rerunning the scripts does not duplicate records.
`assets/inflation.csv` includes annual inflation through October 2026, with
recent values from [DANE's monthly releases](https://www.dane.gov.co/index.php/estadisticas-por-tema/precios-y-costos/indice-de-precios-al-consumidor-ipc/ipc-informacion-tecnica)
and targets from [Banco de la República](https://www.banrep.gov.co/es/blog/meta-inflacion-importancia-estabilidad-precios).

### 4. Starting the Server
- **Preferred local command:**
  ```bash
  uvicorn src.main:app --host 0.0.0.0 --port 3000
  # or use scripts/start.sh (runs migrations then starts app):
  ./scripts/start.sh
  ```
- App will be available at http://localhost:3000

### 5. Developing/Testing with Containers
**Development:**
```bash
docker compose up --build
```
- PostgreSQL stores data in the named `postgres_data` volume. The API waits for
  PostgreSQL to become healthy, runs migrations, and starts FastAPI with reload.
- Database initialization variables apply only when the volume is first created;
  changing them later does not change existing PostgreSQL users, passwords, or
  databases. Preserve the volume when restarting to retain data.
- `.dockerignore` keeps `.env`, private keys, Git history, and common caches out
  of the build context. The development bind mount still exposes the repository,
  including local secrets, to the API container; use trusted images.

**Testing/CI:**
```bash
docker compose -f docker-compose.test.yml run --rm --build banrepco-api-test
```
- This installs test dependencies with `uv sync --group test` and runs pytest inside the container.

### 6. Local Testing (Advanced)
If you want to run tests locally:
```bash
uv sync --group test
pytest
```
- The default suite uses in-memory SQLite and requires neither PostgreSQL nor
  migrations. PostgreSQL integration tests require a separate test database;
  see `tests/integration/README.md`. To run a specific test:
  ```bash
  pytest tests/v1/test_trm_api.py::test_get_trm_data
  ```

### 7. Alembic Migrations (Repeat After Changes)
```bash
alembic upgrade head
# Always run from the repo root.
```

### 8. Formatting and Linting
Ruff is used for both formatting and linting (replaced black, isort, flake8).
```bash
uv sync --group dev
ruff check .        # lint
ruff format .       # format
```
Pre-commit hooks run ruff automatically — see `.pre-commit-config.yaml`.

---

## API Documentation

- Swagger/OpenAPI: http://localhost:3000/docs
- ReDoc: http://localhost:3000/redoc

---

## Quick Reference (Common Commands)

| Task                        | Command                                                      |
|-----------------------------|--------------------------------------------------------------|
| Install deps (local)        | `uv sync`                                                    |
| Install dev deps            | `uv sync --group dev`                                        |
| Run linting                 | `ruff check .`                                              |
| Run formatting             | `ruff format .`                                              |
| Run migrations             | `alembic upgrade head`                                       |
| Start server (local)        | `uvicorn src.main:app --host 0.0.0.0 --port 3000`           |
| Start with script           | `./scripts/start.sh`                                         |
| Build Dev container         | `docker compose build`                                       |
| Run Dev container           | `docker compose up`                                          |
| Run tests (container)        | `docker compose -f docker-compose.test.yml run --rm --build banrepco-api-test` |
| Run tests (local)           | `pytest`                                                     |

---

## Important Gotchas / Notes

- **Python version:** The project supports Python 3.15.x and pins 3.15.2.
- **Dependency management:** Use only uv+uv.lock for installation. Do not use Poetry, even if it's mentioned elsewhere.
- **Mixing tools:** Never mix uv and Poetry commands or environments; you will break the local/CI contract.
- **Database configuration:** Compose overrides `DATABASE_URL` from `.env`; local processes must set their own PostgreSQL `DATABASE_URL`.
- **Migration command:** Always run `alembic upgrade head` from the repo root, before starting the app.
- **Entrypoint:** The canonical ASGI app path is `src.main:app`, not `main:app`.
- **Brittle test:** Some tests assert the version set in `pyproject.toml`. If you update the version, you **must** update the tests accordingly.

---

## Need More Details?
- See `AGENTS.md` for high-signal internal agent/developer tips and advanced workflow specifics.
