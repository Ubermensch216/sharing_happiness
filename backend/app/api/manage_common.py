"""관리 API 공용 헬퍼와 대상자 검증 유틸."""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import case, func, nulls_last, select
from sqlalchemy.orm import Session

from .. import config
from ..codes import (
    GENDERS, MEDICAL_AID_TYPES, canonical_qualifications,
    mask_rrn, normalize_disability_grade, normalize_disability_type, normalize_gender, normalize_medical_aid,
    normalize_rrn, parse_rrn, split_qualifications,
)
from ..db.crypto import rrn_hash
from ..db.models import Allocation, Person
from ..services import catalog
from ..services import roster as roster_svc


def enqueue_ai(request: HttpRequest, kind: str, entity_id: int) -> None:
    q = getattr(request.app.state, "ai_queue", None)
    if q is not None:
        q.enqueue(kind, {"id": entity_id})


def page_out(total: int, items: list, page: int, size: int) -> dict:
    return {"total": total, "page": page, "size": size, "items": items}


def label_expr(col, labels: dict[str, str]):
    return case(labels, value=col, else_=col)


def filter_csv(stmt, col, raw: str):
    if not raw:
        return stmt
    parts = [s.strip() for s in raw.split(",") if s.strip()]
    if not parts:
        return stmt
    return stmt.where(col.in_(parts) if len(parts) > 1 else col == parts[0])


def apply_sort(stmt, sort: str, order: str, cols: dict[str, object], default):
    """정렬 키·방향 화이트리스트 적용. 알 수 없는 키는 기본 정렬로 폴백."""
    col = cols.get(sort)
    if col is None:
        return stmt.order_by(default)
    expr = col.desc() if order == "desc" else col.asc()
    return stmt.order_by(nulls_last(expr), default)


def require_valid_type_category(db: Session, raw_type: str, category: str | None) -> str:
    t = catalog.normalize_type(db, raw_type)
    if not t:
        raise HTTPException(422, f"유형은 {catalog.type_codes(db)} 중 하나")
    if category and not catalog.is_valid_category(db, category, t):
        raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
    return t


def detach_cancelled_allocations(db: Session, fk_col, entity_id: int, attr: str, busy_message: str) -> None:
    """취소되지 않은 배부가 연결되어 있으면 409 거부, 취소된 배부만 남아 있으면 외래키 연결 해제."""
    if db.scalar(select(func.count()).select_from(Allocation).where(fk_col == entity_id, Allocation.status != "cancelled")):
        raise HTTPException(409, busy_message)
    for a in db.scalars(select(Allocation).where(fk_col == entity_id)):
        setattr(a, attr, None)


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    gender: str = ""
    protection_class: str = "일반"
    district: str = ""
    birth_year: int | None = None
    birth_date: date | None = None
    household_note: str = ""
    phone: str = ""
    # 대상자 명부 항목
    rrn: str = ""                      # 가구원주민등록번호(원문 입력, 응답에는 마스킹 값만)
    qualifications: list[str] = Field(default_factory=list, max_length=20)   # 자격분류는 여기서 자동 결정
    household_size: int | None = Field(default=None, ge=1, le=99)
    head_name: str = Field(default="", max_length=60)
    head_rrn: str = ""
    relation_to_head: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=200)
    medical_aid: str = Field(default="", max_length=20)
    disability_type: str = ""
    disability_grade: str = ""
    mobile: str = Field(default="", max_length=40)
    held_qualifications: str = ""


# 감사 로그·오류 메시지에 원문으로 남기지 않는 개인정보 항목
PII_FIELDS = {"phone", "household_note", "rrn", "head_rrn", "mobile", "address"}
ROSTER_TEXT_LIMITS = {"head_name": 60, "relation_to_head": 20, "address": 200, "mobile": 40}


def audit_safe(data: dict) -> dict:
    """감사 로그용: 개인정보 항목은 값 대신 마스킹(주민번호) 또는 '(변경)' 표시만 남긴다."""
    out = {}
    for k, v in data.items():
        if k in ("rrn", "head_rrn"):
            out[k] = mask_rrn(v)
        elif k in PII_FIELDS:
            continue
        else:
            out[k] = v.isoformat() if isinstance(v, date) else v
    return out


def validate_rrn(db: Session, raw, label: str, *, unique_for: int | None = None, check_unique: bool = False) -> str:
    """빈 값 허용. 값이 있으면 13자리 주민번호여야 하고, 가구원 주민번호는 다른 대상자와 겹치면 안 된다."""
    if raw is None or str(raw).strip() == "":
        return ""
    v = normalize_rrn(raw)
    if not v:
        raise HTTPException(422, f"{label} 형식이 올바르지 않습니다 (예: 900101-1234567)")
    if check_unique:
        stmt = select(Person.id).where(Person.rrn_hash == rrn_hash(v))
        if unique_for is not None:
            stmt = stmt.where(Person.id != unique_for)
        if db.scalar(stmt) is not None:
            raise HTTPException(409, f"같은 {label}의 대상자가 이미 있습니다")
    return v


def validate_choice(raw, allowed: list[str], label: str, normalize, current: str | None = None) -> str:
    """선택 목록 값 검증. 엑셀에서 들어온 목록 밖의 기존 값은 그대로 두는 것만 허용한다."""
    v = normalize(raw) if raw not in (None, "") else ""
    if not v or v in allowed or (current is not None and v == current):
        return v
    raise HTTPException(422, f"{label}은(는) {allowed} 중 하나여야 합니다")


def clean_roster_fields(db: Session, data: dict, current: Person | None = None) -> dict:
    """data 안의 명부 항목만 검증·정규화해 돌려준다(없는 키는 건드리지 않음)."""
    out: dict = {}
    pid = current.id if current is not None else None
    if "rrn" in data:
        out["rrn"] = validate_rrn(db, data["rrn"], "가구원주민등록번호", unique_for=pid, check_unique=True)
    if "head_rrn" in data:
        out["head_rrn"] = validate_rrn(db, data["head_rrn"], "가구주주민번호")
    if "qualifications" in data:
        raw = data["qualifications"]
        if raw is not None and not isinstance(raw, (list, str)):
            raise HTTPException(422, "자격명은 목록이어야 합니다")
        quals_map = catalog.qualifications_raw(db)
        all_quals = [q for qs in quals_map.values() for q in qs]
        items = canonical_qualifications(split_qualifications(raw, quals_map), quals_map)
        keep = set(current.qualifications or []) if current else set()   # 엑셀에서 들어온 목록 밖 값은 유지만 허용
        bad = [q for q in items if q not in all_quals and q not in keep]
        if bad:
            raise HTTPException(422, f"자격명은 {all_quals} 중에서 골라야 합니다: {bad}")
        out["qualifications"] = items
    if "disability_type" in data:
        d_types = catalog.disability_types_raw(db)
        out["disability_type"] = validate_choice(data["disability_type"], d_types, "장애유형",
                                                 lambda v: normalize_disability_type(v, d_types),
                                                 current.disability_type if current else None)
    if "disability_grade" in data:
        d_grades = catalog.disability_grades_raw(db)
        out["disability_grade"] = validate_choice(data["disability_grade"], d_grades, "장애정도",
                                                  lambda v: normalize_disability_grade(v, d_grades),
                                                  current.disability_grade if current else None)
    if "medical_aid" in data:
        out["medical_aid"] = validate_choice(data["medical_aid"], MEDICAL_AID_TYPES, "의료급여",
                                             normalize_medical_aid, current.medical_aid if current else None)
    if "household_size" in data:
        raw = data["household_size"]
        if raw in (None, ""):
            out["household_size"] = None
        else:
            try:
                n = int(raw)
            except (TypeError, ValueError) as e:
                raise HTTPException(422, "가구원수는 숫자여야 합니다") from e
            if not 1 <= n <= 99:
                raise HTTPException(422, "가구원수는 1~99 사이여야 합니다")
            out["household_size"] = n
    for k, limit in {**ROSTER_TEXT_LIMITS, "held_qualifications": 2000}.items():
        if k in data:
            v = str(data[k] or "").strip()
            if len(v) > limit:
                raise HTTPException(422, f"{k} 값이 너무 깁니다 (최대 {limit}자)")
            out[k] = v
    return out


def validate_birth_date(bd: date | None) -> date | None:
    if bd is None:
        return None
    if bd.year < 1900 or bd > config.today():
        raise HTTPException(422, "생년월일은 1900년 이후 오늘 이전 날짜여야 합니다")
    return bd


def validate_gender(raw: str | None) -> str:
    if raw is None or str(raw).strip() == "":
        return ""
    g = normalize_gender(raw)
    if not g:
        raise HTTPException(422, f"성별은 {list(GENDERS)} 중 하나여야 합니다")
    return g


def create_person_model(db: Session, body: PersonIn) -> Person:
    names = catalog.protection_names(db)
    if body.protection_class not in names:
        raise HTTPException(422, f"보호구분은 {names} 중 하나")
    data = body.model_dump()
    data.update(clean_roster_fields(db, data))
    if data.get("relation_to_head") == "본인" and data.get("rrn") and not data.get("head_rrn"):
        data["head_rrn"] = data["rrn"]
    data["gender"] = validate_gender(data.get("gender"))
    rrn_bd, rrn_gender = parse_rrn(data["rrn"]) if data["rrn"] else (None, "")
    data["gender"] = data["gender"] or rrn_gender
    bd = validate_birth_date(data.get("birth_date") or rrn_bd)
    data["birth_date"] = bd
    if bd is not None:
        data["birth_year"] = bd.year
    quals = data.pop("qualifications", [])
    p = Person(**data)
    roster_svc.apply_qualifications(db, p, quals)     # 자격분류·보호구분 자동 결정
    db.add(p)
    db.flush()
    return p
