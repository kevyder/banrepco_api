import pytest

from src.db import db_engine


def test_sync_engine_does_not_reuse_libsql_connections(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setattr(db_engine, "get_database_url", lambda: "sqlite+libsql://")
    engine = db_engine.create_sync_engine()

    try:
        with engine.connect() as connection:
            previous_connection = connection.connection.driver_connection

        with engine.connect() as connection:
            assert connection.connection.driver_connection is not previous_connection
    finally:
        engine.dispose()
