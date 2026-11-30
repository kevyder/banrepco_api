import csv
import math
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.inflation import Inflation

DEFAULT_CSV_PATH = Path(__file__).resolve().parents[3] / "assets" / "inflation.csv"
CSV_COLUMNS = {"date", "target", "inflation rate"}


def parse_date(date_str: str) -> tuple[int, int]:
    """Parse a YYYY/MM/DD date into year and month."""
    date_obj = datetime.strptime(date_str, "%Y/%m/%d")
    return date_obj.year, date_obj.month


def parse_number(value: str, *, field: str, required: bool) -> float | None:
    """Parse a finite CSV number; historical targets may be empty."""
    if not value.strip():
        if required:
            raise ValueError(f"{field} is required")
        return None
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite")
    return number


def populate_inflation_data(csv_file_path: str | Path = DEFAULT_CSV_PATH, *, session: Session | None = None) -> int:
    """Insert missing periods without modifying existing records, in one transaction.

    A supplied session is committed or rolled back but not closed. When omitted,
    the project's configured database session is created and closed here.
    """
    owns_session = session is None
    if owns_session:
        # Keep the importer usable with an injected session without loading runtime
        # database configuration or creating an engine at import time.
        from src.db.session import database_session

        session = database_session.session_local()

    try:
        existing_periods = set(session.execute(select(Inflation.year, Inflation.month)).all())
        csv_periods = set()
        inserted = 0
        with open(csv_file_path, encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames is None or set(reader.fieldnames) != CSV_COLUMNS or len(reader.fieldnames) != 3:
                raise ValueError("CSV header must contain date, target, and inflation rate")

            for row in reader:
                try:
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError("expected three CSV fields")
                    year, month = parse_date(row["date"])
                    target = parse_number(row["target"], field="target", required=False)
                    rate = parse_number(row["inflation rate"], field="inflation rate", required=True)
                    period = (year, month)
                    if period in csv_periods:
                        raise ValueError(f"duplicate period {year:04d}/{month:02d}")
                    csv_periods.add(period)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc

                if period not in existing_periods:
                    session.add(Inflation(year=year, month=month, annual_inflation_rate=rate, target=target))
                    inserted += 1

        session.commit()
        return inserted
    except Exception:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":
    count = populate_inflation_data()
    print(f"Successfully populated inflation data: {count} records inserted")
