# PostgreSQL integration tests

These tests are optional and skip when `POSTGRES_TEST_DATABASE_URL` is unset.
Point that variable at a **dedicated test database** (not production) using a
SQLAlchemy PostgreSQL URL, for example:

```sh
POSTGRES_TEST_DATABASE_URL='postgresql+psycopg://user:password@localhost:5432/banrepco_test' \
  uv run --group test pytest tests/integration/test_postgres.py
```

The URL's driver must be installed (for example, `psycopg` for the URL above).
Run `uv run --group test pytest` with the same variable to include these tests
in the full suite. They connect directly to an already available database and
use FastAPI's in-process test client; no API container or external HTTP service
is started or contacted.

The database role needs `CREATE` on the database and permission to use and drop
the schema it creates. Each pytest worker creates a uniquely named schema,
runs the real Alembic migrations there in a subprocess, and drops only that
schema afterward. The connection's `search_path` contains only the test schema;
the tests truncate only tables explicitly qualified within it. Interrupted
runs can leave `banrepco_test_<random hex>` schemas behind. Inspect their
contents and ownership before removing them manually. Use a dedicated database
even with this isolation, and do not run other sessions against the test schema.

The scheduler tests mock the upstream fetches but exercise the real job and
database persistence code. They do not run the scheduler loop, test network
fetching, or validate behavior under concurrent scheduler jobs.
