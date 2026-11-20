"""간단한 스키마 버전 관리. 컬럼 추가 등이 필요하면 MIGRATIONS 에 (버전, 함수) 를 추가한다."""
from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from .models import Setting


def _add_resource_color(s: Session) -> None:
    """v2: 자원 카드 색상 컬럼. 새 DB 는 create_all 이 이미 만들었으므로 없을 때만 추가한다."""
    cols = {row[1] for row in s.execute(text("PRAGMA table_info(resource)"))}
    if "color" not in cols:
        s.execute(text("ALTER TABLE resource ADD COLUMN color VARCHAR(12) NOT NULL DEFAULT ''"))


def _add_person_birth_date(s: Session) -> None:
    """v3: 대상자 생년월일 컬럼."""
    cols = {row[1] for row in s.execute(text("PRAGMA table_info(person)"))}
    if "birth_date" not in cols:
        s.execute(text("ALTER TABLE person ADD COLUMN birth_date DATE"))


def _add_person_gender(s: Session) -> None:
    """v4: 대상자 성별 컬럼."""
    cols = {row[1] for row in s.execute(text("PRAGMA table_info(person)"))}
    if "gender" not in cols:
        s.execute(text("ALTER TABLE person ADD COLUMN gender VARCHAR(10) NOT NULL DEFAULT ''"))


MIGRATIONS: list[tuple[int, Callable[[Session], None]]] = [
    (2, _add_resource_color),
    (3, _add_person_birth_date),
    (4, _add_person_gender),
]


def run_migrations(s: Session, target: int) -> None:
    row = s.get(Setting, "schema_version")
    current = int(row.value) if row else 0
    for ver, fn in MIGRATIONS:
        if current < ver <= target:
            fn(s)
    if row is None:
        s.add(Setting(key="schema_version", value=target))
    elif current < target:
        row.value = target
