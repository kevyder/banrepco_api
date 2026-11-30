"""PostgreSQL integration tests; see README.md in this directory for setup."""

import importlib
import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_pagination import add_pagination
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from src.db.session import database_session
from src.main import validation_exception_handler
from src.models.inflation import Inflation
from src.models.trm import TRM
from src.routes.v1 import inflation, trm

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def postgres_schema():
    url = os.environ.get("POSTGRES_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set POSTGRES_TEST_DATABASE_URL to run PostgreSQL integration tests")
    url = make_url(url)
    if url.get_backend_name() != "postgresql":
        pytest.fail("POSTGRES_TEST_DATABASE_URL must be a PostgreSQL SQLAlchemy URL")

    # The identifier contains only a fixed prefix and random hex; CREATE without
    # IF NOT EXISTS guarantees we never take ownership of an existing schema.
    schema = f"banrepco_test_{uuid4().hex}"
    admin_engine = create_engine(url)
    engine = None
    schema_created = False
    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        schema_created = True
        # No public fallback: unqualified migration, query and DDL names cannot
        # resolve to a user's tables if our schema is missing an object.
        scoped_url = url.update_query_dict({"options": f"-csearch_path={schema}"})
        engine = create_engine(scoped_url)
        with engine.connect() as connection:
            current_schema = connection.scalar(text("SELECT current_schema()"))
            search_path = connection.scalar(text("SHOW search_path"))
            if current_schema != schema or search_path != schema:
                raise RuntimeError("Refusing to run migrations without an isolated PostgreSQL search_path")

        # Run the same Alembic CLI and engine configuration used in deployment,
        # but only in a child process with the schema-scoped URL.
        env = os.environ.copy()
        env.update(ENVIRONMENT="development", DATABASE_URL=scoped_url.render_as_string(hide_password=False))
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
        yield engine, schema
    finally:
        if engine is not None:
            engine.dispose()
        try:
            if schema_created:
                with admin_engine.begin() as connection:
                    connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            admin_engine.dispose()


@pytest.fixture
def pg_engine(postgres_schema):
    engine, schema = postgres_schema
    # Both tables were created by migrations in this run's unique schema.
    with engine.begin() as connection:
        connection.execute(text(f'TRUNCATE TABLE "{schema}".trm, "{schema}".inflation'))
    return engine


@pytest.fixture
def pg_client(pg_engine):
    # Use a private app and a fresh session per request: no global overrides or
    # cross-thread session sharing with other tests or the scheduler.
    app = FastAPI()
    app.add_exception_handler(ValidationError, validation_exception_handler)
    app.include_router(inflation.router, prefix="/v1")
    app.include_router(trm.router, prefix="/v1")
    add_pagination(app)

    def get_test_db():
        with Session(pg_engine) as session:
            yield session

    app.dependency_overrides[database_session.get_db] = get_test_db
    with TestClient(app) as client:
        yield client


@pytest.fixture
def sample_data(pg_engine):
    with Session(pg_engine) as session:
        session.add_all(
            [
                TRM(date=date(2023, 12, 30), value=4000),
                TRM(date=date(2023, 12, 31), value=4001),
                TRM(date=date(2024, 1, 1), value=4002),
                TRM(date=date(2024, 1, 2), value=4003),
                TRM(date=date(2024, 1, 3), value=4004),
                Inflation(year=2023, month=10, annual_inflation_rate=12, target=3),
                Inflation(year=2023, month=11, annual_inflation_rate=11, target=3),
                Inflation(year=2023, month=12, annual_inflation_rate=10, target=3),
                Inflation(year=2024, month=1, annual_inflation_rate=9, target=None),
                Inflation(year=2024, month=2, annual_inflation_rate=8, target=3),
            ]
        )
        session.commit()


def test_migrations_create_expected_schema(postgres_schema):
    engine, schema = postgres_schema
    inspector = inspect(engine)
    assert set(inspector.get_table_names(schema=schema)) == {"alembic_version", "inflation", "trm"}
    inflation_columns = {column["name"] for column in inspector.get_columns("inflation", schema=schema)}
    assert "annual_inflation_rate" in inflation_columns
    assert "inflation_rate" not in inflation_columns
    config = Config(str(ROOT / "alembic.ini"))
    expected_heads = set(ScriptDirectory.from_config(config).get_heads())
    with engine.connect() as connection:
        actual_heads = set(connection.scalars(text(f'SELECT version_num FROM "{schema}".alembic_version')))
    assert actual_heads == expected_heads


@pytest.mark.parametrize(
    ("sort", "expected"),
    [("asc", ["2024-01-01", "2024-01-02"]), ("desc", ["2024-01-01", "2023-12-31"])],
)
def test_trm_pagination_and_sorting(pg_client, sample_data, sort, expected):
    response = pg_client.get("/v1/trm", params={"sort": sort, "page": 2, "size": 2})
    assert response.status_code == 200
    page = response.json()
    assert (page["total"], page["page"], page["size"], page["pages"]) == (5, 2, 2, 3)
    assert [item["date"] for item in page["items"]] == expected


def test_trm_range_specific_and_missing(pg_client, sample_data):
    params = {"start_date": "2023-12-31", "end_date": "2024-01-02", "sort": "desc", "page": 2, "size": 2}
    response = pg_client.get("/v1/trm/by-date-range", params=params)
    assert response.status_code == 200
    assert response.json()["total"] == 3
    assert [item["date"] for item in response.json()["items"]] == ["2023-12-31"]
    response = pg_client.get("/v1/trm/by-date-range", params={**params, "page": 1})
    assert [item["date"] for item in response.json()["items"]] == ["2024-01-02", "2024-01-01"]
    response = pg_client.get("/v1/trm/by-date", params={"specific_date": "2024-01-01"})
    assert response.status_code == 200
    assert response.json() == {"date": "2024-01-01", "value": 4002.0}
    response = pg_client.get("/v1/trm/by-date", params={"specific_date": "2020-01-01"})
    assert response.status_code == 404
    assert "No TRM data found" in response.json()["detail"]
    response = pg_client.get("/v1/trm/by-date-range", params={"start_date": "2020-01-01", "end_date": "2020-01-02"})
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0


@pytest.mark.parametrize(
    ("sort", "expected"),
    [("asc", [(2023, 12), (2024, 1)]), ("desc", [(2023, 12), (2023, 11)])],
)
def test_inflation_pagination_and_sorting(pg_client, sample_data, sort, expected):
    response = pg_client.get("/v1/inflation", params={"sort": sort, "page": 2, "size": 2})
    assert response.status_code == 200
    page = response.json()
    assert (page["total"], page["page"], page["size"], page["pages"]) == (5, 2, 2, 3)
    assert [(item["year"], item["month"]) for item in page["items"]] == expected


def test_inflation_range_specific_and_missing(pg_client, sample_data):
    params = {"start_year": 2023, "start_month": 11, "end_year": 2024, "end_month": 1, "sort": "desc", "size": 2}
    response = pg_client.get("/v1/inflation/date-range", params=params)
    assert response.status_code == 200
    assert response.json()["total"] == 3
    assert [(item["year"], item["month"]) for item in response.json()["items"]] == [(2024, 1), (2023, 12)]
    response = pg_client.get("/v1/inflation/date-range", params={**params, "page": 2})
    assert [(item["year"], item["month"]) for item in response.json()["items"]] == [(2023, 11)]
    response = pg_client.get("/v1/inflation/2024/1")
    assert response.status_code == 200
    assert response.json() == {"year": 2024, "month": 1, "annual_inflation_rate": 9.0, "target": None}
    response = pg_client.get("/v1/inflation/2020/1")
    assert response.status_code == 404
    assert "No inflation data found" in response.json()["detail"]
    response = pg_client.get(
        "/v1/inflation/date-range",
        params={"start_year": 2020, "start_month": 1, "end_year": 2020, "end_month": 12},
    )
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/v1/trm", {"sort": "invalid"}),
        ("/v1/trm", {"page": 0}),
        ("/v1/trm/by-date-range", {"start_date": "2024-01-02", "end_date": "2024-01-01"}),
        ("/v1/inflation", {"size": 101}),
        ("/v1/inflation/date-range", {"start_year": 2023, "start_month": 13, "end_year": 2024, "end_month": 1}),
    ],
)
def test_invalid_endpoint_parameters(pg_client, path, params):
    assert pg_client.get(path, params=params).status_code == 422


def test_scheduler_jobs_persist_and_are_idempotent(pg_engine, pg_client, monkeypatch):
    monkeypatch.setenv("BANREP_WEB_SERVICE_URL", "https://example.invalid")
    monkeypatch.setenv("INFLATION_WEB_SERVICE_URL", "https://example.invalid")
    daily = importlib.import_module("src.jobs.tasks.get_daily_trm")
    monthly = importlib.import_module("src.jobs.tasks.get_monthly_inflation")

    # Patch each job's local reference rather than the application-wide
    # database_session; the job commits using an independent real session.
    job_db = SimpleNamespace(get_db=lambda: iter([Session(pg_engine)]))
    monkeypatch.setattr(daily, "database_session", job_db)
    monkeypatch.setattr(monthly, "database_session", job_db)
    monkeypatch.setattr(daily, "get_daily_trm", lambda: (date(2024, 3, 1), 3900.5))
    monkeypatch.setattr(
        monthly,
        "get_monthly_inflation",
        lambda: {
            "year": 2024,
            "month": 3,
            "target": 3.0,
            "inflation": 7.5,
        },
    )
    for _ in range(2):
        daily.get_daily_trm_job()
        monthly.get_monthly_inflation_job()

    with Session(pg_engine) as session:
        assert len(session.scalars(select(TRM)).all()) == 1
        assert len(session.scalars(select(Inflation)).all()) == 1
    response = pg_client.get("/v1/trm/by-date", params={"specific_date": "2024-03-01"})
    assert response.status_code == 200
    assert response.json() == {"date": "2024-03-01", "value": 3900.5}
    response = pg_client.get("/v1/inflation/2024/3")
    assert response.status_code == 200
    assert response.json() == {"year": 2024, "month": 3, "annual_inflation_rate": 7.5, "target": 3.0}
