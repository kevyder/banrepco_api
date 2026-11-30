import csv
from datetime import datetime
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.db.scripts.populate_inflation import DEFAULT_CSV_PATH, populate_inflation_data
from src.models.base import Base
from src.models.inflation import Inflation


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        yield db
    engine.dispose()


@pytest.fixture
def csv_file(tmp_path):
    def write(content):
        path = tmp_path / "inflation.csv"
        path.write_text(content, encoding="utf-8")
        return path

    return write


def records(session):
    return session.scalars(select(Inflation).order_by(Inflation.year, Inflation.month)).all()


def test_import_missing_periods_preserves_existing_and_is_idempotent(session, csv_file):
    session.add_all(
        [
            Inflation(year=2025, month=8, annual_inflation_rate=99, target=2),
            Inflation(year=2027, month=1, annual_inflation_rate=7, target=3),
        ]
    )
    session.commit()
    path = csv_file("date,target,inflation rate\n1955/07/31,,-0.87\n2025/08/31,3,5.10\n2025/09/30,3,5.18\n")

    assert populate_inflation_data(path, session=session) == 2
    assert populate_inflation_data(path, session=session) == 0
    assert [(r.year, r.month, r.annual_inflation_rate, r.target) for r in records(session)] == [
        (1955, 7, -0.87, None),
        (2025, 8, 99, 2),
        (2025, 9, 5.18, 3),
        (2027, 1, 7, 3),
    ]


@pytest.mark.parametrize(
    "bad_row",
    [
        "2025/02/30,3,5.29",
        "2025/02/28,3,",
        "2025/02/28,3,not-a-number",
        "2025/02/28,3,nan",
        "2025/02/28,inf,5.29",
        "2025/02/28,3",
        "2025/02/28,3,5.29,extra",
        "2025/01/01,3,5.29",  # Duplicate month, even when the day differs.
    ],
)
def test_invalid_csv_rolls_back_whole_import(session, csv_file, bad_row):
    session.add(Inflation(year=2024, month=12, annual_inflation_rate=5.2, target=3))
    session.commit()
    path = csv_file(f"date,target,inflation rate\n2025/01/31,3,5.22\n{bad_row}\n")

    with pytest.raises(ValueError, match="CSV line 3"):
        populate_inflation_data(path, session=session)
    assert [(r.year, r.month) for r in records(session)] == [(2024, 12)]


@pytest.mark.parametrize("header", ["date,target", "date,target,date", "date,target,inflation rate,extra"])
def test_invalid_headers_are_rejected(session, csv_file, header):
    with pytest.raises(ValueError, match="CSV header"):
        populate_inflation_data(csv_file(f"{header}\n"), session=session)
    assert records(session) == []


def test_database_failure_rolls_back_inserts(session, csv_file):
    session.add(Inflation(year=2024, month=12, annual_inflation_rate=5.2, target=3))
    session.commit()
    session.connection().exec_driver_sql(
        "CREATE TRIGGER reject_february BEFORE INSERT ON inflation "
        "WHEN NEW.year = 2025 AND NEW.month = 2 "
        "BEGIN SELECT RAISE(ABORT, 'test failure'); END"
    )
    session.commit()
    path = csv_file("date,target,inflation rate\n2025/01/31,3,5.22\n2025/02/28,3,5.28\n")

    with pytest.raises(IntegrityError, match="test failure"):
        populate_inflation_data(path, session=session)
    assert [(r.year, r.month) for r in records(session)] == [(2024, 12)]


@pytest.mark.parametrize("valid", [True, False])
def test_importer_closes_its_own_session(session, csv_file, monkeypatch, valid):
    from src.db.session import database_session

    owned_session = Session(session.get_bind(), autoflush=False)
    owned_session.close = Mock(wraps=owned_session.close)
    monkeypatch.setattr(database_session, "session_local", lambda: owned_session)
    row = "2025/01/31,3,5.22" if valid else "not-a-date,3,5.22"
    path = csv_file(f"date,target,inflation rate\n{row}\n")

    if valid:
        assert populate_inflation_data(path) == 1
        assert [(r.year, r.month) for r in records(session)] == [(2025, 1)]
    else:
        with pytest.raises(ValueError, match="CSV line 2"):
            populate_inflation_data(path)
        assert records(session) == []
    owned_session.close.assert_called_once()


def test_bundled_csv_is_contiguous_and_importable(session):
    # Published annual IPC, not rounded-index calculations or monthly changes:
    # https://www.dane.gov.co/files/operaciones/IPC/oct2026/graf-IPC-oct2026.html
    # https://www.dane.gov.co/files/operaciones/IPC/ago2026/press-IPC-ago2026.pdf
    # Other months: DANE graf-IPC-{month}{year}.html in each month's IPC folder.
    # Inflation target: https://www.banrep.gov.co/es/blog/meta-inflacion-importancia-estabilidad-precios
    with DEFAULT_CSV_PATH.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    periods = [datetime.strptime(row["date"], "%Y/%m/%d") for row in rows]
    assert (periods[0].year, periods[0].month) == (1955, 7)
    assert (periods[-1].year, periods[-1].month) == (2026, 10)
    assert len(rows) == 856
    assert all(b.year * 12 + b.month == a.year * 12 + a.month + 1 for a, b in zip(periods, periods[1:], strict=False))
    assert [(row["target"], float(row["inflation rate"])) for row in rows[-15:]] == [
        ("3", rate)
        for rate in [5.10, 5.18, 5.51, 5.30, 5.10, 5.35, 5.29, 5.56, 5.68, 5.84, 6.14, 6.03, 6.24, 6.29, 6.30]
    ]
    assert populate_inflation_data(session=session) == len(rows)
    assert populate_inflation_data(session=session) == 0
    assert len(records(session)) == len(rows)
