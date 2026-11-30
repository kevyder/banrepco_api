import os

from dotenv import load_dotenv
from sqlalchemy import create_engine

from src.config.enums import Environment

load_dotenv()


def get_database_url() -> str:
    """Get the appropriate database URL."""

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL is required.")

    return database_url


def create_sync_engine():
    """Create a synchronous SQLAlchemy engine."""

    environment = os.environ.get("ENVIRONMENT")

    if environment != Environment.TESTING.value:
        return create_engine(
            url=get_database_url(),
            pool_pre_ping=True,
        )


db_engine = create_sync_engine()
