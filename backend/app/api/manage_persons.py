"""대상자 CRUD 및 360도 요약 API."""
from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..codes import normalize_gender, parse_rrn
from ..db.models import Allocation, Person
from ..matching import eligibility as el
from ..matching.context import DONE, MatchContext
from ..services import audit, catalog
from ..services import roster as roster_svc
from ..services.roster import ROSTER_DROPPED, find_head, head_filter, household_head, household_members, is_member, member_filter
from ..services.settings import rrn_formatter
from . import serializers as ser
from .deps import actor, get_db
from .manage_common import (
    PersonIn, apply_sort, audit_safe, clean_roster_fields, create_person_model, page_out, validate_birth_date,
    validate_gender,
)

router = APIRouter()


def _birth_dates_from_6(yymmdd: str) -> list[date]:
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    out: list[date] = []
    for century in (1900, 2000):
        try:
            out.append(date(century + yy, mm, dd))
        except ValueError:
            pass
    return out


@router.get("/persons")
def persons(q: str = "", protection: str = "", district: str = "", gender: str = "", roster: str = "",
            qualification_class: str = "", sort: str = "", order: str = "asc", page: int = 1, size: int = 50,
            members: str = "", db: Session = Depends(get_db)):
    """roster: '' 전체 | active 지원 대상 | dropped 명단 제외. qualification_class: 수급자 | 차상위 | none(없음)
    members: '' 가구주(대상자)만 — 검색어가 가구원에 맞으면 그 가구주를 보여 준다 | all 가구원까지 모두"""
    stmt = select(Person)
    heads_only = members != "all"
    if qualification_class:
        stmt = stmt.where(Person.qualification_class == ("" if qualification_class == "none" else qualification_class))
    if roster == "active":
        stmt = stmt.where(Person.roster_status != ROSTER_DROPPED)
    elif roster == "dropped":
        stmt = stmt.where(Person.roster_status == ROSTER_DROPPED)
    if q:
        q_clean = q.strip()
        conds = [Person.name.contains(q_clean), Person.phone.contains(q_clean), Person.district.contains(q_clean),
                 Person.mobile.contains(q_clean), Person.head_name.contains(q_clean), Person.address.contains(q_clean),
                 Person.qualification.contains(q_clean)]
        cand_dates = _birth_dates_from_6(q_clean) if re.fullmatch(r"\d{6}", q_clean) else []
        if cand_dates:                                # 생년월일 6자리(주민번호 앞자리)로 검색 — 암호화된 rrn 대신 birth_date 조회
            conds.append(Person.birth_date.in_(cand_dates))
        if heads_only:                                # 가구원 이름·생년월일 6자리로 찾아도 그 가구주가 나온다
            m_conds = [Person.name.contains(q_clean)]
            if cand_dates:
                m_conds.append(Person.birth_date.in_(cand_dates))
            member_heads = select(Person.head_rrn_hash).where(member_filter(), Person.head_rrn_hash != "", or_(*m_conds))
            conds.append(Person.head_rrn_hash.in_(member_heads))
        stmt = stmt.where(or_(*conds))
    if heads_only:
        stmt = stmt.where(head_filter())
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
        "qualification": Person.qualification, "qualification_class": Person.qualification_class,
        "household_size": Person.household_size,
        "head_name": Person.head_name, "relation_to_head": Person.relation_to_head,
        "disability_type": Person.disability_type, "disability_grade": Person.disability_grade,
        "mobile": Person.mobile, "address": Person.address, "dropped_at": Person.dropped_at,
        "last_allocation": select(func.max(func.coalesce(Allocation.allocate_date, func.date(Allocation.confirmed_at), Allocation.month)))
                           .where(Allocation.person_id == Person.id, Allocation.status.in_(DONE))
                           .correlate(Person).scalar_subquery(),
    }, Person.id)
    rows = list(db.scalars(stmt.offset((page - 1) * size).limit(size)))
    show_rrn = rrn_formatter(db)
    # 화면의 가구주 행 아래에 펼쳐 볼 가구원 목록(한 번의 조회로)
    head_hashes = {p.head_rrn_hash for p in rows if p.head_rrn_hash and not is_member(p)}
    by_head: dict[str, list[Person]] = {}
    if head_hashes:
        for m in db.scalars(select(Person).where(Person.head_rrn_hash.in_(head_hashes), member_filter())
                            .order_by(Person.birth_date, Person.id)):
            by_head.setdefault(m.head_rrn_hash, []).append(m)
    # 목록에 보여 줄 최근 배부 1건과 전체 배부 건수(확정·배부완료)
    ids = [p.id for p in rows]
    last: dict[int, dict] = {}
    counts: dict[int, int] = {}
    if ids:
        counts = dict(db.execute(select(Allocation.person_id, func.count()).where(
            Allocation.person_id.in_(ids), Allocation.status.in_(DONE)).group_by(Allocation.person_id)).all())
        for a in db.scalars(select(Allocation).where(Allocation.person_id.in_(ids), Allocation.status.in_(DONE))
                            .order_by(Allocation.allocate_date.desc().nulls_last(), Allocation.id.desc())):
            if a.person_id not in last:
                last[a.person_id] = {"date": ser.alloc_date(a), "description": a.description, "qty": a.qty, "type": a.type}
    out = []
    for p in rows:
        item = ser.person_out(p, show_rrn)
        item["last_allocation"] = last.get(p.id)
        item["allocation_count"] = counts.get(p.id, 0)
        ms = [] if is_member(p) else by_head.get(p.head_rrn_hash, [])
        item["members"] = [ser.member_out(m, show_rrn) for m in ms]
        out.append(item)
    return page_out(total, out, page, size)


@router.get("/persons/{pid}")
def person_detail(pid: int, db: Session = Depends(get_db)):
    """단건 대상자 상세 조회(소속 가구원 또는 소속 가구주 요약 포함)."""
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    show_rrn = rrn_formatter(db)
    item = ser.person_out(p, show_rrn)
    item["members"] = [] if is_member(p) else [ser.member_out(m, show_rrn) for m in household_members(db, p)]
    head = find_head(db, p) if is_member(p) else None
    item["head"] = ser.member_out(head, show_rrn) if head is not None else None
    return item


@router.get("/persons/{pid}/summary")
def person_summary(pid: int, month: str | None = None, db: Session = Depends(get_db)):
    """민원 접수/상담 화면용 대상자 360도 요약: 이번 달 한도, 유형별 쿨다운, 진행 중 요청, 최근 수혜 이력."""
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    ctx = MatchContext.for_person(db, p, month=month)
    type_names = catalog.type_names(db)
    cat_labels = catalog.category_labels(db)
    type_icons = catalog.type_icons(db)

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
    open_reqs = list(ctx.requests.values())
    open_reqs.sort(key=lambda r: (r.requested_at or ctx.today, r.id), reverse=True)

    recent_allocs = list(db.scalars(
        select(Allocation)
        .where(Allocation.person_id == pid, Allocation.status != "cancelled")
        .order_by(Allocation.id.desc())
        .limit(10)
    ))

    show_rrn = rrn_formatter(db)
    household = []
    if p.head_rrn_hash:
        household = [
            {**ser.member_out(m, show_rrn), "is_self": m.id == p.id, "is_head": not is_member(m)}
            for m in db.scalars(select(Person).where(Person.head_rrn_hash == p.head_rrn_hash).order_by(Person.birth_date, Person.id))
        ]
    head = household_head(db, p)
    return {
        "person": ser.person_out(p, show_rrn),
        # 가구원이면 요청·배부·한도는 가구주 기준이다. 화면은 head_id 로 가구주 요약을 열어야 한다.
        "head_id": head.id if head.id != p.id else None,
        "household": household,
        "month": ctx.month,
        "month_count": ctx.person_month_count(pid),
        "max_monthly_allocations": int(ctx.settings["max_monthly_allocations"]),
        "cooldowns": cooldowns,
        "stats_12m": {"count": ctx.count_12m.get(pid, 0), "amount": int(ctx.amount_12m.get(pid, 0))},
        "open_requests": [ser.request_out(r, p, ctx.today, draft_by_req.get(r.id), cat_labels=cat_labels, type_icons=type_icons) for r in open_reqs],
        "recent_allocations": [ser.allocation_out(a, p, type_icons=type_icons) for a in recent_allocs],
    }


@router.post("/persons", status_code=201)
def person_create(body: PersonIn, request: HttpRequest, db: Session = Depends(get_db)):
    p = create_person_model(db, body)
    audit.log(db, "person.create", "person", p.id, after=audit_safe(body.model_dump(mode="json")), actor=actor(request))
    db.commit()
    return ser.person_out(p, rrn_formatter(db))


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
    roster = clean_roster_fields(db, body, p)
    for k, v in roster.items():
        before[k] = getattr(p, k)
        if k != "qualifications":
            setattr(p, k, v)
    if "qualifications" in roster:
        roster_svc.apply_qualifications(db, p, roster["qualifications"])
    elif p.qualification_class:           # 자격분류가 있으면 보호구분은 자격분류를 따른다(직접 변경보다 우선)
        p.protection_class = roster_svc.protection_for_class(db, p.qualification_class)
    if roster.get("rrn") and before.get("rrn") != roster["rrn"]:
        rrn_bd, rrn_gender = parse_rrn(roster["rrn"])   # 주민번호가 바뀌면 생년월일·성별을 따라 맞춘다(직접 변경한 값 우선)
        if rrn_bd and not body.get("birth_date"):
            before.setdefault("birth_date", p.birth_date.isoformat() if p.birth_date else None)
            before.setdefault("birth_year", p.birth_year)
            p.birth_date, p.birth_year = rrn_bd, rrn_bd.year
        if rrn_gender and (not body.get("gender") or p.gender == before.get("gender")):
            before.setdefault("gender", p.gender)
            p.gender = rrn_gender
    if p.relation_to_head == "본인" and p.rrn and not p.head_rrn:
        before.setdefault("head_rrn", p.head_rrn)
        p.head_rrn = p.rrn
    p.history_only = False
    if {"relation_to_head", "head_rrn", "rrn"} & roster.keys() or "head_rrn" in before:
        db.flush()
        roster_svc.rehome_member_records(db)       # 가구원이 됐으면 그 요청·배부를 가구주에게
    after = {k: (getattr(p, k).isoformat() if k == "birth_date" and getattr(p, k) else getattr(p, k))
             for k in before}
    audit.log(db, "person.update", "person", p.id, before=audit_safe(before), after=audit_safe(after), actor=actor(request))
    db.commit()
    return ser.person_out(p, rrn_formatter(db))


class DropIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@router.post("/persons/{pid}/drop")
def person_drop(pid: int, body: DropIn, request: HttpRequest, db: Session = Depends(get_db)):
    """명단 제외로 분류(자원 연계 제외, 데이터·이력은 보존). 초안 배부는 지우고 확정 대기 배부는 목록으로 알려 준다."""
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    if p.roster_status == ROSTER_DROPPED:
        raise HTTPException(409, "이미 명단 제외된 대상자입니다")
    out = roster_svc.drop_person(db, p, body.reason.strip() or "담당자가 직접 명단 제외")
    audit.log(db, "person.drop", "person", pid, after={"reason": p.dropped_reason, "drafts_removed": out["drafts_removed"],
                                                       "members_dropped": out["members_dropped"],
                                                       "pending_confirmed": len(out["pending_confirmed"])}, actor=actor(request))
    db.commit()
    return {"person": ser.person_out(p, rrn_formatter(db)), **out}


@router.post("/persons/{pid}/restore")
def person_restore(pid: int, request: HttpRequest, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if p is None:
        raise HTTPException(404, "대상자를 찾을 수 없습니다")
    if p.roster_status != ROSTER_DROPPED:
        raise HTTPException(409, "명단 제외 상태가 아닙니다")
    before = {"reason": p.dropped_reason}
    n = roster_svc.restore_person(db, p)
    audit.log(db, "person.restore", "person", pid, before=before, after={"members_restored": n}, actor=actor(request))
    db.commit()
    return {**ser.person_out(p, rrn_formatter(db)), "members_restored": n}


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
