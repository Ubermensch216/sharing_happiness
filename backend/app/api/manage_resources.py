"""자원·기탁자 CRUD API."""
from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from .. import config
from ..codes import RESOURCE_COLORS, valid_color
from ..db.models import Allocation, Donor, Resource
from ..io.excel_import import district_from_addr
from ..services import audit, catalog
from . import serializers as ser
from .deps import actor, get_db
from .manage_common import (
    apply_sort, detach_cancelled_allocations, enqueue_ai, label_expr, page_out, require_valid_type_category,
)

router = APIRouter()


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
                   page: int = 1, size: int = 50, db: Session = Depends(get_db)):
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
    stmt = apply_sort(stmt, sort, order, {
        "id": Resource.id, "description": Resource.description, "donor": Donor.name,
        "qty": Resource.qty_allocated, "type": label_expr(Resource.type, type_names),
        "category": label_expr(Resource.category, cat_labels), "expires_at": Resource.expires_at,
        "donated_at": Resource.donated_at,
    }, Resource.id.desc())
    rows = list(db.scalars(stmt.offset((page - 1) * size).limit(size)))
    # 배부 완료 여부 표시용: 배부완료(전달) 수량과 받은 사람 수
    stats: dict[int, tuple[int, int]] = {}
    if rows:
        for rid, delivered, people in db.execute(
                select(Allocation.resource_id,
                       func.sum(case((Allocation.status == "delivered", Allocation.qty), else_=0)),
                       func.count(func.distinct(Allocation.person_id)))
                .where(Allocation.resource_id.in_([r.id for r in rows]), Allocation.status.in_(("confirmed", "delivered")))
                .group_by(Allocation.resource_id)):
            stats[rid] = (int(delivered or 0), int(people or 0))
    out = []
    for r in rows:
        item = ser.resource_out(r, cat_labels=cat_labels)
        item["qty_delivered"], item["recipients"] = stats.get(r.id, (0, 0))
        out.append(item)
    return page_out(total, out, page, size)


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
    t = require_valid_type_category(db, body.type, body.category)
    if not valid_color(body.color):
        raise HTTPException(422, f"색상은 {list(RESOURCE_COLORS)} 중 하나")
    donated = body.donated_at or config.today()
    r = Resource(donor_id=_get_or_make_donor(db, body), type=t, category=body.category or catalog.default_category(db, t),
                 description=body.description, color=body.color, unit_price=body.unit_price, qty_total=body.qty_total,
                 expires_at=body.expires_at, donated_at=donated, month=donated.strftime("%Y-%m"))
    db.add(r)
    db.flush()
    audit.log(db, "resource.create", "resource", r.id, after={"type": t, "qty": body.qty_total}, actor=actor(request))
    db.commit()
    enqueue_ai(request, "resource", r.id)
    return ser.resource_out(r, cat_labels=catalog.category_labels(db), type_icons=catalog.type_icons(db))


@router.patch("/resources/{rid}")
def resource_update(rid: int, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Resource, rid)
    if r is None:
        raise HTTPException(404, "자원을 찾을 수 없습니다")
    before: dict = {}
    text_changed = False
    if "qty_total" in body:
        try:
            q = int(body["qty_total"])
        except (TypeError, ValueError) as e:
            raise HTTPException(422, "수량은 숫자여야 합니다") from e
        if q < r.qty_allocated or q < 0:
            raise HTTPException(422, f"이미 배부된 수량({r.qty_allocated})보다 작게 줄일 수 없습니다")
        before["qty_total"] = r.qty_total
        r.qty_total = q
    if "description" in body:
        before["description"] = r.description
        r.description = str(body["description"] or "")[:200]
        text_changed = True
    if "unit_price" in body:
        try:
            up = int(body["unit_price"])
        except (TypeError, ValueError) as e:
            raise HTTPException(422, "단가는 0 이상의 숫자여야 합니다") from e
        if up < 0:
            raise HTTPException(422, "단가는 0 이상이어야 합니다")
        before["unit_price"] = r.unit_price
        r.unit_price = up
    if "category" in body:
        if body["category"] and not catalog.is_valid_category(db, body["category"], r.type):
            raise HTTPException(422, "세부분류가 유형과 맞지 않습니다")
        before["category"] = r.category
        r.category = body["category"] or catalog.default_category(db, r.type)
        r.reviewed = True
    if "color" in body:
        if not valid_color(body["color"]):
            raise HTTPException(422, f"색상은 {list(RESOURCE_COLORS)} 중 하나")
        before["color"] = r.color
        r.color = body["color"] or ""
    if "expires_at" in body:
        before["expires_at"] = r.expires_at.isoformat() if r.expires_at else None
        try:
            r.expires_at = date.fromisoformat(body["expires_at"]) if body["expires_at"] else None
        except (TypeError, ValueError) as e:
            raise HTTPException(422, "유통기한 형식이 올바르지 않습니다 (YYYY-MM-DD)") from e
    if "reviewed" in body:
        before["reviewed"] = r.reviewed
        r.reviewed = bool(body["reviewed"])
    r.version += 1
    if text_changed:
        r.ai_status = "none"
    after = {k: (getattr(r, k).isoformat() if k == "expires_at" and getattr(r, k) else getattr(r, k)) for k in before}
    audit.log(db, "resource.update", "resource", r.id, before=before, after=after, actor=actor(request))
    db.commit()
    if text_changed:
        enqueue_ai(request, "resource", r.id)
    return ser.resource_out(r, cat_labels=catalog.category_labels(db), type_icons=catalog.type_icons(db))


@router.delete("/resources/{rid}")
def resource_delete(rid: int, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Resource, rid)
    if r is None:
        raise HTTPException(404, "자원을 찾을 수 없습니다")
    detach_cancelled_allocations(db, Allocation.resource_id, rid, "resource_id", "배부 이력이 있는 자원은 삭제할 수 없습니다")
    audit.log(db, "resource.delete", "resource", rid, before={"type": r.type, "description": r.description}, actor=actor(request))
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.get("/donors")
def donors(q: str = "", db: Session = Depends(get_db)):
    stmt = select(Donor).order_by(Donor.name)
    if q:
        stmt = stmt.where(Donor.name.contains(q))
    return [ser.donor_out(d) for d in db.scalars(stmt.limit(500))]
