"""표 기반 관리 화면용 CRUD (대상자·요청·자원·기탁자·배부)."""
from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import case, func, nulls_last, or_, select
from sqlalchemy.orm import Session

from ..codes import CATEGORY_LABELS, RESOURCE_COLORS, TYPES, is_valid_category, normalize_type, valid_color
from ..db.models import Allocation, Donor, Person, Request, Resource
from ..io.excel_import import district_from_addr
from ..matching.context import MatchContext, add_months, months_between
from ..services import audit, catalog
from ..services.settings import cooldown_for
from . import serializers as ser
from .board import masked
from .deps import actor, get_db

router = APIRouter(prefix="/api", tags=["manage"])


def _ai(request: HttpRequest, kind: str, entity_id: int) -> None:
    q = getattr(request.app.state, "ai_queue", None)
    if q is not None:
        q.enqueue(kind, {"id": entity_id})


def _page(total: int, items: list, page: int, size: int) -> dict:
    return {"total": total, "page": page, "size": size, "items": items}


def _label_expr(col, labels: dict[str, str]):
    return case(labels, value=col, else_=col)


def _apply_sort(stmt, sort: str, order: str, cols: dict[str, object], default):
    """정렬 키·방향 화이트리스트 적용. 알 수 없는 키는 기본 정렬로 폴백."""
    col = cols.get(sort)
    if col is None:
        return stmt.order_by(default)
    expr = col.desc() if order == "desc" else col.asc()
    return stmt.order_by(nulls_last(expr), default)


# ---------------- 대상자 ----------------
class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    protection_class: str = "일반"
    district: str = ""
    birth_year: int | None = None
    birth_date: date | None = None
    household_note: str = ""
    phone: str = ""


def _validate_birth_date(bd: date | None) -> date | None:
    if bd is None:
        return None
    if bd.year < 1900 or bd > date.today():
        raise HTTPException(422, "생년월일은 1900년 이후 오늘 이전 날짜여야 합니다")
    return bd


@router.get("/persons")
def persons(q: str = "", protection: str = "", district: str = "", sort: str = "", order: str = "asc",
            page: int = 1, size: int = 50, reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Person)
    if q:
        q_clean = q.strip()
        stmt = stmt.where(or_(Person.name.contains(q_clean), Person.phone.contains(q_clean), Person.district.contains(q_clean)))
    if protection:
        stmt = stmt.where(Person.protection_class == protection)
    if district:
        stmt = stmt.where(Person.district == district)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    stmt = _apply_sort(stmt, sort, order, {
        "name": Person.name, "protection_class": Person.protection_class,
        "district": Person.district, "birth_date": Person.birth_date,
        "phone": Person.phone, "household_note": Person.household_note,
    }, Person.id)
    rows = db.scalars(stmt.offset((page - 1) * size).limit(size))
    mask = masked(db, reveal)
    return _page(total, [ser.person_out(p, mask) for p in rows], page, size)


@router.get("/persons/{pid}/summary")
def person_summary(pid: int, month: str | None = None, reveal: bool = False, db: Session = Depends(get_db)):
    """민원 접수/상담 화면용 대상자 360도 요약: 이번 달 한도, 유형별 쿨다운, 진행 중 요청, 최근 수혜 이력."""
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    ctx = MatchContext.build(db, month=month, with_vectors=False)
    mask = masked(db, reveal)
    type_names = catalog.type_names(db)

    # 유형별 현재 쿨다운 현황
    cooldowns: list[dict] = []
    for t_code in catalog.type_codes(db):
        months = cooldown_for(ctx.settings, t_code)
        if months <= 0:
            continue
        latest = None
        for typ, d, _amt in ctx.done_hist.get(pid, ()):
            if typ == t_code and d is not None and months_between(d, ctx.today) < months:
                if latest is None or d > latest:
                    latest = d
        if latest is not None:
            avail = add_months(latest, months)
            left = max(1, months - months_between(latest, ctx.today))
            cooldowns.append({
                "type": t_code, "type_name": type_names.get(t_code, t_code),
                "last_date": latest.isoformat(), "available_from": avail.isoformat(), "months_left": left,
            })

    # 진행 중인 요청 + 연결된 초안 ID
    drafts = list(db.scalars(select(Allocation).where(Allocation.person_id == pid, Allocation.status == "draft")))
    draft_by_req: dict[int, list[int]] = {}
    for a in drafts:
        if a.request_id:
            draft_by_req.setdefault(a.request_id, []).append(a.id)
    open_reqs = [r for r in ctx.requests.values() if r.person_id == pid]
    open_reqs.sort(key=lambda r: (r.requested_at or ctx.today, r.id), reverse=True)

    # 최근 배부 이력 (취소 제외, 최신순 최대 10건)
    recent_allocs = list(db.scalars(
        select(Allocation)
        .where(Allocation.person_id == pid, Allocation.status != "cancelled")
        .order_by(Allocation.id.desc())
        .limit(10)
    ))

    return {
        "person": ser.person_out(p, mask),
        "month": ctx.month,
        "month_count": ctx.person_month_count(pid),
        "max_monthly_allocations": int(ctx.settings["max_monthly_allocations"]),
        "cooldowns": cooldowns,
        "stats_12m": {"count": ctx.count_12m.get(pid, 0), "amount": int(ctx.amount_12m.get(pid, 0))},
        "open_requests": [ser.request_out(r, p, mask, ctx.today, draft_by_req.get(r.id)) for r in open_reqs],
        "recent_allocations": [ser.allocation_out(a, mask, p) for a in recent_allocs],
    }


@router.post("/persons", status_code=201)
def person_create(body: PersonIn, request: HttpRequest, db: Session = Depends(get_db)):
    names = catalog.protection_names(db)
    if body.protection_class not in names:
        raise HTTPException(422, f"보호구분은 {names} 중 하나")
    data = body.model_dump()
    bd = _validate_birth_date(data.get("birth_date"))
    if bd is not None:
        data["birth_year"] = bd.year
    p = Person(**data)
    db.add(p)
    db.flush()
    audit.log(db, "person.create", "person", p.id, after=body.model_dump(mode="json", exclude={"phone", "household_note"}), actor=actor(request))
    db.commit()
    return ser.person_out(p, masked(db))


@router.patch("/persons/{pid}")
def person_update(pid: int, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    before = {}
    for k in ("name", "protection_class", "district", "birth_year", "birth_date", "household_note", "phone"):
        if k in body:
            if k == "protection_class" and body[k] not in catalog.protection_names(db):
                raise HTTPException(422, "보호구분 값 오류")
            before[k] = getattr(p, k).isoformat() if k == "birth_date" and getattr(p, k) else getattr(p, k)
            if k == "birth_date":
                raw = body[k]
                try:
                    bd = _validate_birth_date(date.fromisoformat(raw) if raw else None)
                except ValueError as e:
                    raise HTTPException(422, "생년월일 형식이 올바르지 않습니다 (YYYY-MM-DD)") from e
                p.birth_date = bd
                p.birth_year = bd.year if bd else None
            else:
                setattr(p, k, body[k])
    p.history_only = False
    audit.log(db, "person.update", "person", p.id, before={k: v for k, v in before.items() if k not in ("phone", "household_note")}, actor=actor(request))
    db.commit()
    return ser.person_out(p, masked(db))


@router.delete("/persons/{pid}")
def person_delete(pid: int, request: HttpRequest, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    if db.scalar(select(func.count()).select_from(Allocation).where(Allocation.person_id == pid)):
        raise HTTPException(409, "배부 이력이 있는 대상자는 삭제할 수 없습니다")
    audit.log(db, "person.delete", "person", pid, before={"district": p.district, "protection_class": p.protection_class}, actor=actor(request))
    db.delete(p)
    db.commit()
    return {"ok": True}


# ---------------- 요청 ----------------
class AiPreviewIn(BaseModel):
    source: str = ""
    needs: list[dict] = Field(default_factory=list)
    urgency: int | None = Field(default=None, ge=1, le=5)
    tags: list[str] = Field(default_factory=list)
    summary: str = ""
    confidence: float | None = Field(default=None, ge=0, le=1)


class RequestIn(BaseModel):
    person_id: int | None = None
    person: PersonIn | None = None
    type: str
    category: str | None = None
    detail: str = ""
    requested_at: date | None = None
    ai_preview: AiPreviewIn | None = None


_REQ_STATUS_LABELS = {"open": "대기", "matched": "매칭됨", "fulfilled": "해결", "closed": "종료"}
_ALLOC_STATUS_LABELS = {"draft": "초안", "confirmed": "확정", "delivered": "배부완료", "cancelled": "취소"}


@router.get("/requests")
def requests_list(status: str = "", type: str = "", q: str = "", month: str = "", sort: str = "", order: str = "asc",
                  page: int = 1, size: int = 50, reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Request, Person).join(Person, Person.id == Request.person_id)
    if status:
        parts = [s.strip() for s in status.split(",") if s.strip()]
        stmt = stmt.where(Request.status.in_(parts) if len(parts) > 1 else Request.status == parts[0])
    if type:
        stmt = stmt.where(Request.type == type)
    if month:
        stmt = stmt.where(Request.month == month)
    if q:
        stmt = stmt.where(or_(Person.name.contains(q), Request.detail.contains(q)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    type_names = catalog.type_names(db)
    stmt = _apply_sort(stmt, sort, order, {
        "name": Person.name, "type": _label_expr(Request.type, type_names), "detail": Request.detail,
        "requested_at": Request.requested_at, "status": _label_expr(Request.status, _REQ_STATUS_LABELS),
        "ai": Request.ai_urgency,
    }, Request.id.desc())
    rows = db.execute(stmt.offset((page - 1) * size).limit(size)).all()
    mask = masked(db, reveal)
    return _page(total, [ser.request_out(r, p, mask) for r, p in rows], page, size)


@router.post("/requests", status_code=201)
def request_create(body: RequestIn, request: HttpRequest, db: Session = Depends(get_db)):
    t = catalog.normalize_type(db, body.type)
    if not t:
        raise HTTPException(422, f"유형은 {catalog.type_codes(db)} 중 하나")
    if body.category and not catalog.is_valid_category(db, body.category, t):
        raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
    if body.person_id:
        person = db.get(Person, body.person_id)
        if person is None:
            raise HTTPException(404, "대상자를 찾을 수 없습니다")
    elif body.person:
        names = catalog.protection_names(db)
        if body.person.protection_class not in names:
            raise HTTPException(422, f"보호구분은 {names} 중 하나")
        pdata = body.person.model_dump()
        bd = _validate_birth_date(pdata.get("birth_date"))
        if bd is not None:
            pdata["birth_year"] = bd.year
        person = Person(**pdata)
        db.add(person)
        db.flush()
    else:
        raise HTTPException(422, "person_id 또는 person 이 필요합니다")
    rd = body.requested_at or date.today()
    r = Request(person_id=person.id, type=t, category=body.category, detail=body.detail, requested_at=rd,
                month=rd.strftime("%Y-%m"), status="open")
    if body.ai_preview is not None:
        pv = body.ai_preview
        r.ai_needs = pv.needs
        r.ai_urgency = pv.urgency
        r.ai_tags = pv.tags
        r.ai_summary = pv.summary
        r.ai_confidence = pv.confidence
        r.ai_status = "done" if pv.source == "llm" else ("fallback" if pv.needs or pv.urgency else "none")
    db.add(r)
    db.flush()
    audit.log(db, "request.create", "request", r.id, after={"type": t, "person_id": person.id}, actor=actor(request))
    db.commit()
    _ai(request, "request", r.id)
    return ser.request_out(r, person, masked(db))


@router.patch("/requests/{rid}")
def request_update(rid: int, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Request, rid)
    if r is None:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    changed_text = False
    if "type" in body:
        t = catalog.normalize_type(db, body["type"])
        if not t:
            raise HTTPException(422, "유형 값 오류")
        r.type, changed_text = t, True
    if "category" in body:
        if body["category"] and not catalog.is_valid_category(db, body["category"], r.type):
            raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
        r.category = body["category"] or None
    if "detail" in body:
        r.detail, changed_text = body["detail"], True
    if "status" in body:
        if body["status"] not in ("open", "matched", "fulfilled", "closed"):
            raise HTTPException(422, "상태 값 오류")
        r.status = body["status"]
    if "reviewed" in body:
        r.reviewed = bool(body["reviewed"])
    if changed_text:
        r.ai_status = "none"
    audit.log(db, "request.update", "request", r.id, after={k: body[k] for k in body if k != "detail"}, actor=actor(request))
    db.commit()
    if changed_text:
        _ai(request, "request", r.id)
    return ser.request_out(r, r.person, masked(db))


@router.delete("/requests/{rid}")
def request_delete(rid: int, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Request, rid)
    if r is None:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    if db.scalar(select(func.count()).select_from(Allocation).where(Allocation.request_id == rid, Allocation.status != "cancelled")):
        raise HTTPException(409, "배부가 연결된 요청은 삭제할 수 없습니다 (종결 처리하세요)")
    for a in db.scalars(select(Allocation).where(Allocation.request_id == rid)):
        a.request_id = None
    audit.log(db, "request.delete", "request", rid, before={"type": r.type, "status": r.status}, actor=actor(request))
    db.delete(r)
    db.commit()
    return {"ok": True}


# ---------------- 자원/기탁자 ----------------
class DonorIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    phone: str = ""
    addr: str = ""


class ResourceIn(BaseModel):
    donor_id: int | None = None
    donor: DonorIn | None = None
    type: str
    category: str = ""
    description: str = ""
    color: str = ""
    unit_price: int = Field(default=0, ge=0)
    qty_total: int = Field(gt=0)
    expires_at: date | None = None
    donated_at: date | None = None


@router.get("/resources")
def resources_list(type: str = "", q: str = "", only_free: bool = False, sort: str = "", order: str = "asc",
                   page: int = 1, size: int = 50, reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Resource)
    joined_donor = False
    if type:
        stmt = stmt.where(Resource.type == type)
    if q:
        q_clean = q.strip()
        conds = [Resource.description.contains(q_clean), Donor.name.contains(q_clean)]
        m = re.fullmatch(r"(?:자원-)?(\d+)", q_clean)
        if m:
            conds.append(Resource.id == int(m.group(1)))
        stmt = stmt.outerjoin(Resource.donor).where(or_(*conds))
        joined_donor = True
    if only_free:
        stmt = stmt.where(Resource.qty_total > Resource.qty_allocated)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    if sort == "donor" and not joined_donor:
        stmt = stmt.outerjoin(Resource.donor)
    type_names = catalog.type_names(db)
    cat_labels = catalog.category_labels(db)
    stmt = _apply_sort(stmt, sort, order, {
        "id": Resource.id, "description": Resource.description, "donor": Donor.name,
        "qty": Resource.qty_allocated, "type": _label_expr(Resource.type, type_names),
        "category": _label_expr(Resource.category, cat_labels), "expires_at": Resource.expires_at,
    }, Resource.id.desc())
    rows = db.scalars(stmt.offset((page - 1) * size).limit(size))
    mask = masked(db, reveal)
    return _page(total, [ser.resource_out(r, mask, cat_labels=cat_labels) for r in rows], page, size)


def _get_or_make_donor(db: Session, body: ResourceIn) -> int | None:
    if body.donor_id:
        if db.get(Donor, body.donor_id) is None:
            raise HTTPException(404, "기탁자를 찾을 수 없습니다")
        return body.donor_id
    if body.donor:
        d = db.scalars(select(Donor).where(Donor.name == body.donor.name, Donor.phone == body.donor.phone)).first()
        if d is None:
            d = Donor(name=body.donor.name, phone=body.donor.phone, addr=body.donor.addr, district=district_from_addr(body.donor.addr))
            db.add(d)
            db.flush()
        return d.id
    return None


@router.post("/resources", status_code=201)
def resource_create(body: ResourceIn, request: HttpRequest, db: Session = Depends(get_db)):
    t = catalog.normalize_type(db, body.type)
    if not t:
        raise HTTPException(422, f"유형은 {catalog.type_codes(db)} 중 하나")
    if body.category and not catalog.is_valid_category(db, body.category, t):
        raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
    if not valid_color(body.color):
        raise HTTPException(422, f"색상은 {list(RESOURCE_COLORS)} 중 하나")
    donated = body.donated_at or date.today()
    r = Resource(donor_id=_get_or_make_donor(db, body), type=t, category=body.category or catalog.default_category(db, t),
                 description=body.description, color=body.color, unit_price=body.unit_price, qty_total=body.qty_total,
                 expires_at=body.expires_at, donated_at=donated, month=donated.strftime("%Y-%m"))
    db.add(r)
    db.flush()
    audit.log(db, "resource.create", "resource", r.id, after={"type": t, "qty": body.qty_total}, actor=actor(request))
    db.commit()
    _ai(request, "resource", r.id)
    return ser.resource_out(r, masked(db), cat_labels=catalog.category_labels(db))


@router.patch("/resources/{rid}")
def resource_update(rid: int, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Resource, rid)
    if r is None:
        raise HTTPException(404, "자원을 찾을 수 없습니다")
    text_changed = False
    if "qty_total" in body:
        q = int(body["qty_total"])
        if q < r.qty_allocated:
            raise HTTPException(422, f"이미 배부된 수량({r.qty_allocated})보다 작게 줄일 수 없습니다")
        r.qty_total = q
    for k in ("description", "unit_price"):
        if k in body:
            setattr(r, k, body[k])
            text_changed = text_changed or k == "description"
    if "category" in body:
        if body["category"] and not catalog.is_valid_category(db, body["category"], r.type):
            raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
        r.category = body["category"] or catalog.default_category(db, r.type)
        r.reviewed = True
    if "color" in body:
        if not valid_color(body["color"]):
            raise HTTPException(422, f"색상은 {list(RESOURCE_COLORS)} 중 하나")
        r.color = body["color"] or ""
    if "expires_at" in body:
        r.expires_at = date.fromisoformat(body["expires_at"]) if body["expires_at"] else None
    if "reviewed" in body:
        r.reviewed = bool(body["reviewed"])
    r.version += 1
    if text_changed:
        r.ai_status = "none"
    audit.log(db, "resource.update", "resource", r.id, after={k: body[k] for k in body}, actor=actor(request))
    db.commit()
    if text_changed:
        _ai(request, "resource", r.id)
    return ser.resource_out(r, masked(db), cat_labels=catalog.category_labels(db))


@router.delete("/resources/{rid}")
def resource_delete(rid: int, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Resource, rid)
    if r is None:
        raise HTTPException(404, "자원을 찾을 수 없습니다")
    if db.scalar(select(func.count()).select_from(Allocation).where(Allocation.resource_id == rid, Allocation.status != "cancelled")):
        raise HTTPException(409, "배부 이력이 있는 자원은 삭제할 수 없습니다")
    for a in db.scalars(select(Allocation).where(Allocation.resource_id == rid)):
        a.resource_id = None
    audit.log(db, "resource.delete", "resource", rid, before={"type": r.type, "description": r.description}, actor=actor(request))
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.get("/donors")
def donors(q: str = "", reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Donor).order_by(Donor.name)
    if q:
        stmt = stmt.where(Donor.name.contains(q))
    mask = masked(db, reveal)
    return [ser.donor_out(d, mask) for d in db.scalars(stmt.limit(500))]


# ---------------- 배부 ----------------
@router.get("/allocations")
def allocations_list(status: str = "", month: str = "", person_id: int | None = None, type: str = "",
                     q: str = "", sort: str = "", order: str = "asc", page: int = 1, size: int = 50,
                     reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Allocation, Person).join(Person, Person.id == Allocation.person_id)
    if status:
        parts = [s.strip() for s in status.split(",") if s.strip()]
        stmt = stmt.where(Allocation.status.in_(parts) if len(parts) > 1 else Allocation.status == parts[0])
    if month:
        stmt = stmt.where(Allocation.month == month)
    if person_id:
        stmt = stmt.where(Allocation.person_id == person_id)
    if type:
        stmt = stmt.where(Allocation.type == type)
    if q:
        stmt = stmt.where(or_(Person.name.contains(q), Allocation.description.contains(q)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    stmt = _apply_sort(stmt, sort, order, {
        "month": Allocation.month, "person_name": Person.name, "description": Allocation.description,
        "qty": Allocation.qty, "amount": Allocation.amount,
        "status": _label_expr(Allocation.status, _ALLOC_STATUS_LABELS),
        "source": Allocation.source, "score": Allocation.score,
    }, Allocation.id.desc())
    rows = db.execute(stmt.offset((page - 1) * size).limit(size)).all()
    mask = masked(db, reveal)
    return _page(total, [ser.allocation_out(a, mask, p) for a, p in rows], page, size)
