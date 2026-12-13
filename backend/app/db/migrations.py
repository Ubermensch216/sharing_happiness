"""간단한 스키마 버전 관리. 컬럼 추가 등이 필요하면 MIGRATIONS 에 (버전, 함수) 를 추가한다."""
from __future__ import annotations

import json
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


ROSTER_COLUMNS: list[tuple[str, str]] = [
    ("rrn", "VARCHAR(14) NOT NULL DEFAULT ''"),
    ("qualification", "VARCHAR(30) NOT NULL DEFAULT ''"),
    ("household_size", "INTEGER"),
    ("head_name", "VARCHAR(60) NOT NULL DEFAULT ''"),
    ("head_rrn", "VARCHAR(14) NOT NULL DEFAULT ''"),
    ("relation_to_head", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("address", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("medical_aid", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("disability_type", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("disability_grade", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("mobile", "VARCHAR(40) NOT NULL DEFAULT ''"),
    ("held_qualifications", "TEXT NOT NULL DEFAULT ''"),
]


def _add_person_roster(s: Session) -> None:
    """v5: 대상자 명부 항목(자격명·가구·장애·주민번호 등)과 주민번호 색인."""
    cols = {row[1] for row in s.execute(text("PRAGMA table_info(person)"))}
    for name, ddl in ROSTER_COLUMNS:
        if name not in cols:
            s.execute(text(f"ALTER TABLE person ADD COLUMN {name} {ddl}"))
    s.execute(text("CREATE INDEX IF NOT EXISTS ix_person_rrn ON person (rrn)"))
    s.execute(text("CREATE INDEX IF NOT EXISTS ix_person_head_rrn ON person (head_rrn)"))


def _add_person_roster_status(s: Session) -> None:
    """v6: 명단 제외(자격 상실·명부 누락) 분류."""
    cols = {row[1] for row in s.execute(text("PRAGMA table_info(person)"))}
    if "roster_status" not in cols:
        s.execute(text("ALTER TABLE person ADD COLUMN roster_status VARCHAR(12) NOT NULL DEFAULT ''"))
    if "dropped_at" not in cols:
        s.execute(text("ALTER TABLE person ADD COLUMN dropped_at DATETIME"))
    if "dropped_reason" not in cols:
        s.execute(text("ALTER TABLE person ADD COLUMN dropped_reason VARCHAR(200) NOT NULL DEFAULT ''"))
    s.execute(text("CREATE INDEX IF NOT EXISTS ix_person_roster_status ON person (roster_status)"))


def _add_person_qualification_list(s: Session) -> None:
    """v7: 자격명 여러 개(JSON 목록) + 자동 자격분류. 기존 단일 자격명은 목록으로 옮긴다(값 손실 없음)."""
    from ..codes import canonical_qualifications, classify_qualifications, join_qualifications, split_qualifications

    cols = {row[1] for row in s.execute(text("PRAGMA table_info(person)"))}
    if "qualifications" not in cols:
        s.execute(text("ALTER TABLE person ADD COLUMN qualifications JSON NOT NULL DEFAULT '[]'"))
    if "qualification_class" not in cols:
        s.execute(text("ALTER TABLE person ADD COLUMN qualification_class VARCHAR(10) NOT NULL DEFAULT ''"))
    s.execute(text("CREATE INDEX IF NOT EXISTS ix_person_qualification_class ON person (qualification_class)"))
    rows = s.execute(text("SELECT id, qualification, qualifications FROM person WHERE qualification != ''")).all()
    for pid, single, current in rows:
        try:
            have = json.loads(current) if current else []
        except (TypeError, ValueError):
            have = []
        if have:
            continue                                      # 이미 옮겨진 행(재실행 안전)
        items = canonical_qualifications(split_qualifications(single))
        s.execute(text("UPDATE person SET qualifications=:q, qualification=:j, qualification_class=:c WHERE id=:id"),
                  {"q": json.dumps(items, ensure_ascii=False), "j": join_qualifications(items),
                   "c": classify_qualifications(items), "id": pid})
    # 자격분류가 정해진 사람은 보호구분(매칭 가중치·필터·현황)도 그 값에 맞춘다
    from ..services.roster import protection_for_class

    for cls in ("수급자", "차상위"):
        s.execute(text("UPDATE person SET protection_class=:p WHERE qualification_class=:c"),
                  {"p": protection_for_class(s, cls), "c": cls})


def _household_head_only(s: Session) -> None:
    """v8: 대상자는 가구주만. 요청·배부에 원래 가구원(member_id)을 남기고, 가구원 앞으로 된 요청·배부는 가구주 앞으로 옮긴다."""
    for table in ("request", "allocation"):
        cols = {row[1] for row in s.execute(text(f"PRAGMA table_info({table})"))}
        if "member_id" not in cols:
            s.execute(text(f"ALTER TABLE {table} ADD COLUMN member_id INTEGER"))
    s.flush()
    from ..services.roster import rehome_member_records

    rehome_member_records(s)


MIGRATIONS: list[tuple[int, Callable[[Session], None]]] = [
    (2, _add_resource_color),
    (3, _add_person_birth_date),
    (4, _add_person_gender),
    (5, _add_person_roster),
    (6, _add_person_roster_status),
    (7, _add_person_qualification_list),
    (8, _household_head_only),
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
