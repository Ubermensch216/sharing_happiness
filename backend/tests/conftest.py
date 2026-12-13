from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["HAPPY_TODAY"] = "2026-11-19"   # 테스트 기준일 고정
os.environ["HAPPY_AI"] = "0"               # 테스트는 기본적으로 Ollama를 호출하지 않는다
os.environ.setdefault("HAPPY_DATA_DIR", str(ROOT / "var" / "test"))

from app.db.session import init_db, make_engine  # noqa: E402

DATA = ROOT / "data"
EXCEL = {
    "beneficiaries": DATA / "beneficiaries_test_data.xlsx",
    "resources": DATA / "resources_test_data.xlsx",
    "allocations": DATA / "allocations_test_data.xlsx",
}
ROSTER = DATA / "roster_test_data.xlsx"     # 가구 단위 명부(가구주·가구원). 기본 fixture 에는 넣지 않는다
TODAY = date(2026, 11, 19)


@pytest.fixture()
def engine():
    e = make_engine(":memory:")
    init_db(e)
    yield e
    e.dispose()


@pytest.fixture()
def session(engine):
    with sessionmaker(bind=engine, expire_on_commit=False)() as s:
        yield s


@pytest.fixture()
def imported(session: Session):
    from app.io.excel_import import import_all
    out = import_all(session, EXCEL)
    session.commit()
    return out
