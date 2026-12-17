"""요청 CRUD 및 상태 전이(종결·다시 열기) API."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import config
from ..db.models import Allocation, Person, Request
from ..services import audit, catalog
from ..services.roster import household_head
from ..services.allocation import sync_request_status
from . import serializers as ser
from .deps import actor, get_db
from .manage_common import (
    PersonIn, apply_sort, create_person_model, detach_cancelled_allocations,
    enqueue_ai, filter_csv, label_expr, page_out, require_valid_type_category,
)

router = APIRouter()

_REQ_STATUS_LABELS = {"open": "대기", "matched": "일부 해결", "fulfilled": "해결", "closed": "담당자 종결"}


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


@router.get("/requests")
def requests_list(status: str = "", type: str = "", q: str = "", month: str = "", sort: str = "", order: str = "asc",
                  page: int = 1, size: int = 50, db: Session = Depends(get_db)):
    stmt = select(Request, Person).join(Person, Person.id == Request.person_id)
    stmt = filter_csv(stmt, Request.status, status)
    if type:
        stmt = stmt.where(Request.type == type)
    if month:
        stmt = stmt.where(Request.month == month)
    if q:
        stmt = stmt.where(or_(Person.name.contains(q), Request.detail.contains(q)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    type_names = catalog.type_names(db)
    stmt = apply_sort(stmt, sort, order, {
        "name": Person.name, "type": label_expr(Request.type, type_names), "detail": Request.detail,
        "requested_at": Request.requested_at, "status": label_expr(Request.status, _REQ_STATUS_LABELS),
        "ai": Request.ai_urgency,
    }, Request.id.desc())
    rows = db.execute(stmt.offset((page - 1) * size).limit(size)).all()
    cat_labels, type_icons = catalog.category_labels(db), catalog.type_icons(db)
    return page_out(total, [ser.request_out(r, p, cat_labels=cat_labels, type_icons=type_icons) for r, p in rows], page, size)


@router.post("/requests", status_code=201)
def request_create(body: RequestIn, request: HttpRequest, db: Session = Depends(get_db)):
    t = require_valid_type_category(db, body.type, body.category)
    if body.person_id:
        person = db.get(Person, body.person_id)
        if person is None:
            raise HTTPException(404, "대상자를 찾을 수 없습니다")
    elif body.person:
        person = create_person_model(db, body.person)
    else:
        raise HTTPException(422, "person_id 또는 person 이 필요합니다")
    head = household_head(db, person)          # 가구원 앞으로 들어온 요청은 가구주 앞으로 귀속
    member_id = person.id if head.id != person.id else None
    person = head
    rd = body.requested_at or config.today()
    r = Request(person_id=person.id, member_id=member_id, type=t, category=body.category, detail=body.detail, requested_at=rd,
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
    audit.log(db, "request.create", "request", r.id, after={"type": t, "person_id": person.id, "member_id": member_id}, actor=actor(request))
    db.commit()
    enqueue_ai(request, "request", r.id)
    return ser.request_out(r, person)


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
        raise HTTPException(422, "요청 상태는 직접 변경할 수 없습니다 (종결/다시 열기 기능을 사용하세요)")
    if "reviewed" in body:
        r.reviewed = bool(body["reviewed"])
    if changed_text:
        r.ai_status = "none"
    audit.log(db, "request.update", "request", r.id, after={k: body[k] for k in body if k != "detail"}, actor=actor(request))
    db.commit()
    if changed_text:
        enqueue_ai(request, "request", r.id)
    return ser.request_out(r, r.person)


@router.post("/requests/{rid}/close")
def request_close(rid: int, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Request, rid)
    if r is None:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    if r.status not in ("open", "matched"):
        raise HTTPException(409, "대기 또는 일부 해결 상태의 요청만 종결할 수 있습니다")
    prev = r.status
    drafts = list(db.scalars(select(Allocation).where(Allocation.request_id == rid, Allocation.status == "draft")))
    for d in drafts:
        db.delete(d)
    r.status = "closed"
    audit.log(db, "request.close", "request", r.id, before={"status": prev},
              after={"status": "closed", "dropped_drafts": len(drafts)}, actor=actor(request))
    db.commit()
    return ser.request_out(r, r.person)


@router.post("/requests/{rid}/reopen")
def request_reopen(rid: int, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Request, rid)
    if r is None:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    if r.status != "closed":
        raise HTTPException(409, "종결된 요청만 다시 열 수 있습니다")
    sync_request_status(db, r)
    audit.log(db, "request.reopen", "request", r.id, before={"status": "closed"}, after={"status": r.status}, actor=actor(request))
    db.commit()
    return ser.request_out(r, r.person)


@router.delete("/requests/{rid}")
def request_delete(rid: int, request: HttpRequest, db: Session = Depends(get_db)):
    r = db.get(Request, rid)
    if r is None:
        raise HTTPException(404, "요청을 찾을 수 없습니다")
    detach_cancelled_allocations(db, Allocation.request_id, rid, "request_id", "배부가 연결된 요청은 삭제할 수 없습니다 (종결 처리하세요)")
    audit.log(db, "request.delete", "request", rid, before={"type": r.type, "status": r.status}, actor=actor(request))
    db.delete(r)
    db.commit()
    return {"ok": True}
