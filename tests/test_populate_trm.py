from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db.scripts.populate_trm import populate_trm_data
from src.models.trm import TRM


def test_import_preserves_existing_and_is_idempotent(db_session_test: Session, tmp_path):
    db_session_test.add(TRM(date=date(2025, 1, 1), value=10))
    db_session_test.commit()
    path = tmp_path / "trm.csv"
    path.write_text("\ufeffdate,value\n2025/01/01,20\n2025/01/02,30\n", encoding="utf-8")

    assert populate_trm_data(db_session_test, path) == 1
    assert populate_trm_data(db_session_test, path) == 0
    rows = db_session_test.scalars(select(TRM).order_by(TRM.date)).all()
    assert [(row.date, row.value) for row in rows] == [(date(2025, 1, 1), 10), (date(2025, 1, 2), 30)]


@pytest.mark.parametrize("bad_row", ["2025/02/30,3", "2025/01/02,nan", "2025/01/01,4", "2025/01/02"])
def test_import_rolls_back_invalid_csv(db_session_test: Session, tmp_path, bad_row):
    path = tmp_path / "trm.csv"
    path.write_text(f"date,value\n2025/01/01,10\n{bad_row}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="CSV line 3"):
        populate_trm_data(db_session_test, path)
    assert db_session_test.scalars(select(TRM)).all() == []
