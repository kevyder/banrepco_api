import csv
import math
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db.session import database_session
from src.models.trm import TRM

DEFAULT_CSV_PATH = Path(__file__).resolve().parents[3] / "assets" / "trm.csv"


def populate_trm_data(db: Session, csv_file_path: str | Path = DEFAULT_CSV_PATH) -> int:
    """Insert missing TRM dates without changing existing records."""
    try:
        existing_dates = set(db.scalars(select(TRM.date)))
        csv_dates = set()
        inserted = 0
        with open(csv_file_path, encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames is None or set(reader.fieldnames) != {"date", "value"} or len(reader.fieldnames) != 2:
                raise ValueError("CSV header must contain date and value")

            for row in reader:
                try:
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError("expected two CSV fields")
                    date = datetime.strptime(row["date"], "%Y/%m/%d").date()
                    value = float(row["value"])
                    if not math.isfinite(value):
                        raise ValueError("value must be finite")
                    if date in csv_dates:
                        raise ValueError(f"duplicate date {date}")
                    csv_dates.add(date)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc

                if date not in existing_dates:
                    db.add(TRM(date=date, value=value))
                    inserted += 1
        db.commit()
        return inserted
    except Exception:
        db.rollback()
        raise


if __name__ == "__main__":
    with database_session.session_local() as db:
        count = populate_trm_data(db)
    print(f"Successfully populated TRM data: {count} records inserted")
