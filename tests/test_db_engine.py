import pytest
from sqlalchemy.pool import QueuePool

from src.db import db_engine


def test_sync_engine_uses_database_url(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/banrepco")
    engine = db_engine.create_sync_engine()

    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.host == "localhost"
        assert isinstance(engine.pool, QueuePool)
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()


def test_missing_database_url(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValueError, match="DATABASE_URL is required"):
        db_engine.get_database_url()
