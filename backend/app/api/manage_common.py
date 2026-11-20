"""관리 API 공용 헬퍼와 대상자 검증 유틸."""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import case, func, nulls_last, select
from sqlalchemy.orm import Session

from ..codes import GENDERS, normalize_gender
from ..db.models import Allocation, Person
from ..services import catalog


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


def validate_birth_date(bd: date | None) -> date | None:
    if bd is None:
        return None
    if bd.year < 1900 or bd > date.today():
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
    data["gender"] = validate_gender(data.get("gender"))
    bd = validate_birth_date(data.get("birth_date"))
    if bd is not None:
        data["birth_year"] = bd.year
    p = Person(**data)
    db.add(p)
    db.flush()
    return p
