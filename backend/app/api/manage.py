"""표 기반 관리 화면용 CRUD (대상자·요청·자원·기탁자·배부)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..codes import RESOURCE_COLORS, TYPES, is_valid_category, normalize_type, valid_color
from ..db.models import Allocation, Donor, Person, Request, Resource
from ..io.excel_import import district_from_addr
from ..services import audit, catalog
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


# ---------------- 대상자 ----------------
class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    protection_class: str = "일반"
    district: str = ""
    birth_year: int | None = None
    household_note: str = ""
    phone: str = ""


@router.get("/persons")
def persons(q: str = "", protection: str = "", district: str = "", page: int = 1, size: int = 50,
            reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Person)
    if q:
        stmt = stmt.where(Person.name.contains(q))
    if protection:
        stmt = stmt.where(Person.protection_class == protection)
    if district:
        stmt = stmt.where(Person.district == district)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Person.id).offset((page - 1) * size).limit(size))
    mask = masked(db, reveal)
    return _page(total, [ser.person_out(p, mask) for p in rows], page, size)


@router.post("/persons", status_code=201)
def person_create(body: PersonIn, request: HttpRequest, db: Session = Depends(get_db)):
    names = catalog.protection_names(db)
    if body.protection_class not in names:
        raise HTTPException(422, f"보호구분은 {names} 중 하나")
    p = Person(**body.model_dump())
    db.add(p)
    db.flush()
    audit.log(db, "person.create", "person", p.id, after=body.model_dump(exclude={"phone", "household_note"}), actor=actor(request))
    db.commit()
    return ser.person_out(p, masked(db))


@router.patch("/persons/{pid}")
def person_update(pid: int, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    before = {}
    for k in ("name", "protection_class", "district", "birth_year", "household_note", "phone"):
        if k in body:
            if k == "protection_class" and body[k] not in catalog.protection_names(db):
                raise HTTPException(422, "보호구분 값 오류")
            before[k] = getattr(p, k)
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
class RequestIn(BaseModel):
    person_id: int | None = None
    person: PersonIn | None = None
    type: str
    category: str | None = None
    detail: str = ""
    requested_at: date | None = None


@router.get("/requests")
def requests_list(status: str = "", type: str = "", q: str = "", month: str = "", page: int = 1, size: int = 50,
                  reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Request, Person).join(Person, Person.id == Request.person_id)
    if status:
        stmt = stmt.where(Request.status == status)
    if type:
        stmt = stmt.where(Request.type == type)
    if month:
        stmt = stmt.where(Request.month == month)
    if q:
        stmt = stmt.where(or_(Person.name.contains(q), Request.detail.contains(q)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Request.id.desc()).offset((page - 1) * size).limit(size)).all()
    mask = masked(db, reveal)
    return _page(total, [ser.request_out(r, p, mask) for r, p in rows], page, size)


@router.post("/requests", status_code=201)
def request_create(body: RequestIn, request: HttpRequest, db: Session = Depends(get_db)):
    t = normalize_type(body.type)
    if not t:
        raise HTTPException(422, f"유형은 {list(TYPES)} 중 하나")
    if body.category and not is_valid_category(body.category, t):
        raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
    if body.person_id:
        person = db.get(Person, body.person_id)
        if person is None:
            raise HTTPException(404, "대상자를 찾을 수 없습니다")
    elif body.person:
        person = Person(**body.person.model_dump())
        db.add(person)
        db.flush()
    else:
        raise HTTPException(422, "person_id 또는 person 이 필요합니다")
    rd = body.requested_at or date.today()
    r = Request(person_id=person.id, type=t, category=body.category, detail=body.detail, requested_at=rd,
                month=rd.strftime("%Y-%m"), status="open")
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
        t = normalize_type(body["type"])
        if not t:
            raise HTTPException(422, "유형 값 오류")
        r.type, changed_text = t, True
    if "category" in body:
        if body["category"] and not is_valid_category(body["category"], r.type):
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
def resources_list(type: str = "", q: str = "", only_free: bool = False, page: int = 1, size: int = 50,
                   reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Resource)
    if type:
        stmt = stmt.where(Resource.type == type)
    if q:
        stmt = stmt.where(Resource.description.contains(q))
    if only_free:
        stmt = stmt.where(Resource.qty_total > Resource.qty_allocated)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Resource.id.desc()).offset((page - 1) * size).limit(size))
    mask = masked(db, reveal)
    return _page(total, [ser.resource_out(r, mask) for r in rows], page, size)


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
    t = normalize_type(body.type)
    if not t:
        raise HTTPException(422, f"유형은 {list(TYPES)} 중 하나")
    if body.category and not is_valid_category(body.category, t):
        raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
    if not valid_color(body.color):
        raise HTTPException(422, f"색상은 {list(RESOURCE_COLORS)} 중 하나")
    donated = body.donated_at or date.today()
    r = Resource(donor_id=_get_or_make_donor(db, body), type=t, category=body.category or f"{t}_ETC",
                 description=body.description, color=body.color, unit_price=body.unit_price, qty_total=body.qty_total,
                 expires_at=body.expires_at, donated_at=donated, month=donated.strftime("%Y-%m"))
    db.add(r)
    db.flush()
    audit.log(db, "resource.create", "resource", r.id, after={"type": t, "qty": body.qty_total}, actor=actor(request))
    db.commit()
    _ai(request, "resource", r.id)
    return ser.resource_out(r, masked(db))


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
        if body["category"] and not is_valid_category(body["category"], r.type):
            raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
        r.category = body["category"] or f"{r.type}_ETC"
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
    return ser.resource_out(r, masked(db))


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
                     q: str = "", page: int = 1, size: int = 50, reveal: bool = False, db: Session = Depends(get_db)):
    stmt = select(Allocation, Person).join(Person, Person.id == Allocation.person_id)
    if status:
        stmt = stmt.where(Allocation.status == status)
    if month:
        stmt = stmt.where(Allocation.month == month)
    if person_id:
        stmt = stmt.where(Allocation.person_id == person_id)
    if type:
        stmt = stmt.where(Allocation.type == type)
    if q:
        stmt = stmt.where(or_(Person.name.contains(q), Allocation.description.contains(q)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Allocation.id.desc()).offset((page - 1) * size).limit(size)).all()
    mask = masked(db, reveal)
    return _page(total, [ser.allocation_out(a, mask, p) for a, p in rows], page, size)
