"""대상자 CRUD 및 360도 요약 API."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..codes import normalize_gender
from ..db.models import Allocation, Person
from ..matching import eligibility as el
from ..matching.context import MatchContext
from ..services import audit, catalog
from . import serializers as ser
from .deps import actor, get_db
from .manage_common import (
    PersonIn, apply_sort, create_person_model, page_out, validate_birth_date, validate_gender,
)

router = APIRouter()


@router.get("/persons")
def persons(q: str = "", protection: str = "", district: str = "", gender: str = "", sort: str = "", order: str = "asc",
            page: int = 1, size: int = 50, db: Session = Depends(get_db)):
    stmt = select(Person)
    if q:
        q_clean = q.strip()
        stmt = stmt.where(or_(Person.name.contains(q_clean), Person.phone.contains(q_clean), Person.district.contains(q_clean)))
    if protection:
        stmt = stmt.where(Person.protection_class == protection)
    if district:
        stmt = stmt.where(Person.district == district)
    if gender:
        stmt = stmt.where(Person.gender == (normalize_gender(gender) or gender))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    stmt = apply_sort(stmt, sort, order, {
        "name": Person.name, "gender": Person.gender, "protection_class": Person.protection_class,
        "district": Person.district, "birth_date": Person.birth_date,
        "phone": Person.phone, "household_note": Person.household_note,
    }, Person.id)
    rows = db.scalars(stmt.offset((page - 1) * size).limit(size))
    return page_out(total, [ser.person_out(p) for p in rows], page, size)


@router.get("/persons/{pid}/summary")
def person_summary(pid: int, month: str | None = None, db: Session = Depends(get_db)):
    """민원 접수/상담 화면용 대상자 360도 요약: 이번 달 한도, 유형별 쿨다운, 진행 중 요청, 최근 수혜 이력."""
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    ctx = MatchContext.build(db, month=month, with_vectors=False)
    type_names = catalog.type_names(db)

    cooldowns: list[dict] = []
    for t_code in catalog.type_codes(db):
        cd = el.active_cooldown(ctx, pid, t_code)
        if cd is not None:
            latest, avail, left = cd
            cooldowns.append({
                "type": t_code, "type_name": type_names.get(t_code, t_code),
                "last_date": latest.isoformat(), "available_from": avail.isoformat(), "months_left": left,
            })

    drafts = list(db.scalars(select(Allocation).where(Allocation.person_id == pid, Allocation.status == "draft")))
    draft_by_req: dict[int, list[int]] = {}
    for a in drafts:
        if a.request_id:
            draft_by_req.setdefault(a.request_id, []).append(a.id)
    open_reqs = [r for r in ctx.requests.values() if r.person_id == pid]
    open_reqs.sort(key=lambda r: (r.requested_at or ctx.today, r.id), reverse=True)

    recent_allocs = list(db.scalars(
        select(Allocation)
        .where(Allocation.person_id == pid, Allocation.status != "cancelled")
        .order_by(Allocation.id.desc())
        .limit(10)
    ))

    return {
        "person": ser.person_out(p),
        "month": ctx.month,
        "month_count": ctx.person_month_count(pid),
        "max_monthly_allocations": int(ctx.settings["max_monthly_allocations"]),
        "cooldowns": cooldowns,
        "stats_12m": {"count": ctx.count_12m.get(pid, 0), "amount": int(ctx.amount_12m.get(pid, 0))},
        "open_requests": [ser.request_out(r, p, ctx.today, draft_by_req.get(r.id)) for r in open_reqs],
        "recent_allocations": [ser.allocation_out(a, p) for a in recent_allocs],
    }


@router.post("/persons", status_code=201)
def person_create(body: PersonIn, request: HttpRequest, db: Session = Depends(get_db)):
    p = create_person_model(db, body)
    audit.log(db, "person.create", "person", p.id, after=body.model_dump(mode="json", exclude={"phone", "household_note"}), actor=actor(request))
    db.commit()
    return ser.person_out(p)


@router.patch("/persons/{pid}")
def person_update(pid: int, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    before = {}
    for k in ("name", "gender", "protection_class", "district", "birth_year", "birth_date", "household_note", "phone"):
        if k in body:
            if k == "protection_class" and body[k] not in catalog.protection_names(db):
                raise HTTPException(422, "보호구분 값 오류")
            before[k] = getattr(p, k).isoformat() if k == "birth_date" and getattr(p, k) else getattr(p, k)
            if k == "birth_date":
                raw = body[k]
                try:
                    bd = validate_birth_date(date.fromisoformat(raw) if raw else None)
                except ValueError as e:
                    raise HTTPException(422, "생년월일 형식이 올바르지 않습니다 (YYYY-MM-DD)") from e
                p.birth_date = bd
                p.birth_year = bd.year if bd else None
            elif k == "gender":
                p.gender = validate_gender(body[k])
            else:
                setattr(p, k, body[k])
    p.history_only = False
    audit.log(db, "person.update", "person", p.id, before={k: v for k, v in before.items() if k not in ("phone", "household_note")}, actor=actor(request))
    db.commit()
    return ser.person_out(p)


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
