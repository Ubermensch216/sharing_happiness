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


def _security_and_indexes(s: Session) -> None:
    """v9: 주민번호 암호화 + 해시 색인, RBAC 사용자/세션 컬럼, 누락 성능 인덱스 보강."""
    from .crypto import encrypt_rrn, is_encrypted, rrn_hash

    p_cols = {row[1] for row in s.execute(text("PRAGMA table_info(person)"))}
    if "rrn_hash" not in p_cols:
        s.execute(text("ALTER TABLE person ADD COLUMN rrn_hash VARCHAR(64) NOT NULL DEFAULT ''"))
    if "head_rrn_hash" not in p_cols:
        s.execute(text("ALTER TABLE person ADD COLUMN head_rrn_hash VARCHAR(64) NOT NULL DEFAULT ''"))
    s.execute(text("CREATE INDEX IF NOT EXISTS ix_person_rrn_hash ON person (rrn_hash)"))
    s.execute(text("CREATE INDEX IF NOT EXISTS ix_person_head_rrn_hash ON person (head_rrn_hash)"))

    # 기존 평문 주민번호를 AES-256-GCM 으로 암호화하고 HMAC 검색 해시를 채운다(재실행 안전)
    rows = s.execute(text(
        "SELECT id, rrn, head_rrn, rrn_hash, head_rrn_hash FROM person "
        "WHERE rrn != '' OR head_rrn != ''")).all()
    for pid, raw_rrn, raw_head, cur_rh, cur_hh in rows:
        new_rrn = encrypt_rrn(raw_rrn) if raw_rrn and not is_encrypted(raw_rrn) else (raw_rrn or "")
        new_head = encrypt_rrn(raw_head) if raw_head and not is_encrypted(raw_head) else (raw_head or "")
        new_rh = rrn_hash(new_rrn) if new_rrn else ""
        new_hh = rrn_hash(new_head) if new_head else ""
        if (new_rrn, new_head, new_rh, new_hh) != (raw_rrn or "", raw_head or "", cur_rh or "", cur_hh or ""):
            s.execute(text(
                "UPDATE person SET rrn=:r, head_rrn=:h, rrn_hash=:rh, head_rrn_hash=:hh WHERE id=:id"),
                {"r": new_rrn, "h": new_head, "rh": new_rh, "hh": new_hh, "id": pid})

    # RBAC: auth_session.user_id 컬럼 + 기존 auth_credential → 기본 admin 계정 이관
    s_cols = {row[1] for row in s.execute(text("PRAGMA table_info(auth_session)"))}
    if "user_id" not in s_cols:
        s.execute(text("ALTER TABLE auth_session ADD COLUMN user_id INTEGER"))
    s.execute(text("CREATE INDEX IF NOT EXISTS ix_auth_session_user_id ON auth_session (user_id)"))

    has_users = s.execute(text("SELECT COUNT(*) FROM auth_user")).scalar() or 0
    if not has_users:
        cred = s.execute(text("SELECT password_hash FROM auth_credential WHERE id=1")).first()
        if cred and cred[0]:
            s.execute(text(
                "INSERT INTO auth_user (username, display_name, role, password_hash, active) "
                "VALUES ('admin', '관리자', 'admin', :ph, 1)"), {"ph": cred[0]})
            admin_id = s.execute(text("SELECT id FROM auth_user WHERE username='admin'")).scalar()
            if admin_id:
                s.execute(text("UPDATE auth_session SET user_id=:uid WHERE user_id IS NULL"), {"uid": admin_id})

    # 누락 성능 인덱스 보강 및 설명 캐시 무효화 지문 컬럼
    ec_cols = {row[1] for row in s.execute(text("PRAGMA table_info(explanation_cache)"))}
    if "facts_hash" not in ec_cols:
        s.execute(text("ALTER TABLE explanation_cache ADD COLUMN facts_hash VARCHAR(16) NOT NULL DEFAULT ''"))
    for ddl in (
        "CREATE INDEX IF NOT EXISTS ix_request_ai_status ON request (ai_status)",
        "CREATE INDEX IF NOT EXISTS ix_request_reviewed ON request (reviewed)",
        "CREATE INDEX IF NOT EXISTS ix_resource_ai_status ON resource (ai_status)",
        "CREATE INDEX IF NOT EXISTS ix_resource_reviewed ON resource (reviewed)",
        "CREATE INDEX IF NOT EXISTS ix_allocation_batch_id ON allocation (batch_id)",
        "CREATE INDEX IF NOT EXISTS ix_audit_log_entity ON audit_log (entity, entity_id)",
    ):
        s.execute(text(ddl))


def _normalize_medical_aid(s: Session) -> None:
    """v10: '의료급여1종'/'의료급여2종' 등을 표준 '1종'/'2종'으로 정규화한다."""
    from ..codes import normalize_medical_aid

    rows = s.execute(text("SELECT id, medical_aid FROM person WHERE medical_aid != ''")).all()
    for pid, raw in rows:
        norm = normalize_medical_aid(raw)
        if norm != raw:
            s.execute(text("UPDATE person SET medical_aid=:m WHERE id=:id"), {"m": norm, "id": pid})


MIGRATIONS: list[tuple[int, Callable[[Session], None]]] = [
    (2, _add_resource_color),
    (3, _add_person_birth_date),
    (4, _add_person_gender),
    (5, _add_person_roster),
    (6, _add_person_roster_status),
    (7, _add_person_qualification_list),
    (8, _household_head_only),
    (9, _security_and_indexes),
    (10, _normalize_medical_aid),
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
