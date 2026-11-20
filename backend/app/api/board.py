"""매칭 보드: 보드 데이터, 후보 산출, 초안·확정, 자동 배치."""
from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..db.models import Allocation, Person, Request
from ..matching import eligibility as el
from ..matching.context import MatchContext
from ..matching.engine import candidates_for_request, candidates_for_resource
from ..matching.scoring import effective_weights, request_factors, score_pair
from ..services import allocation as svc
from ..services import autopilot, backup, catalog
from ..services.settings import get_settings
from . import serializers as ser
from .deps import actor, get_db

router = APIRouter(prefix="/api", tags=["board"])


def masked(db: Session, reveal: bool = False) -> bool:
    """항상 실명 표시. (요구사항: 화면에서 이름을 비식별 처리하지 않는다. 저장된 설정값과 무관하게 False)"""
    return False


def _month(month: str | None) -> str:
    return month or config.today().strftime("%Y-%m")


def _alloc_error(e: svc.AllocationError) -> JSONResponse:
    if isinstance(e, svc.OverrideRequired):
        return JSONResponse(status_code=409, content={"code": "OVERRIDE_REQUIRED", "message": str(e), "violations": e.violations})
    return JSONResponse(status_code=422, content={"code": "NOT_ALLOWED", "message": str(e), "violations": e.violations})


@router.get("/board")
def board(month: str | None = None, reveal: bool = False, db: Session = Depends(get_db)):
    month = _month(month)
    mask = masked(db, reveal)
    ctx = MatchContext.build(db, month=month)
    drafts = svc.list_drafts(db, month)
    by_req: dict[int, list[int]] = defaultdict(list)
    for a in drafts:
        if a.request_id:
            by_req[a.request_id].append(a.id)
    cat_labels = catalog.category_labels(db)
    resources = [ser.resource_out(r, mask, ctx, cat_labels=cat_labels) for r in ctx.resources.values()
                 if r.qty_remaining > 0 or ctx.draft_qty_by_resource.get(r.id)]
    completed = sum(1 for r in ctx.resources.values() if r.qty_remaining == 0 and r.qty_total > 0)
    # 정렬: 유통기한 임박 → 재고 많은 순
    resources.sort(key=lambda r: (not r["expiring_soon"], r["expiry_days"] if r["expiry_days"] is not None else 9999, -r["qty_free"]))
    requests = [ser.request_out(r, ctx.persons[r.person_id], mask, ctx.today, by_req.get(r.id)) for r in ctx.requests.values()]
    requests.sort(key=lambda r: (-r["wait_days"], r["id"]))
    confirmed = list(db.scalars(select(Allocation).where(Allocation.status.in_(("confirmed", "delivered")),
                                                         Allocation.month == month).order_by(Allocation.id.desc())))
    n_conf, n_open = len(confirmed), len(requests)
    return {
        "month": month, "today": ctx.today.isoformat(),
        "resources": resources, "requests": requests,
        "drafts": [ser.allocation_out(a, mask) for a in drafts],
        "confirmed": [ser.allocation_out(a, mask) for a in confirmed[:200]],
        "progress": {"confirmed": n_conf, "drafts": len(drafts), "open_requests": n_open,
                     "percent": round(100 * n_conf / (n_conf + n_open), 1) if (n_conf + n_open) else 0.0,
                     "completed_resources": completed},
        "settings": {k: v for k, v in ctx.settings.items() if k in ("max_monthly_allocations", "cooldown_months", "strategy", "weights")},
    }


class CandidatesIn(BaseModel):
    resource_id: int | None = None
    request_id: int | None = None
    strategy: float | None = Field(default=None, ge=0, le=1)
    month: str | None = None


@router.post("/match/candidates")
def candidates(body: CandidatesIn, db: Session = Depends(get_db)):
    if (body.resource_id is None) == (body.request_id is None):
        raise HTTPException(422, "resource_id 또는 request_id 중 하나만 지정하세요")
    ctx = MatchContext.build(db, month=_month(body.month))
    if body.resource_id is not None:
        if body.resource_id not in ctx.resources:
            raise HTTPException(404, "자원을 찾을 수 없습니다")
        return {"direction": "resource", "items": candidates_for_resource(ctx, body.resource_id, body.strategy)}
    if body.request_id not in ctx.requests:
        raise HTTPException(404, "열린 요청을 찾을 수 없습니다")
    return {"direction": "request", "items": candidates_for_request(ctx, body.request_id, body.strategy)}


class MatchPreviewIn(BaseModel):
    request_id: int | None = None
    person_id: int | None = None
    protection_class: str = "일반"
    district: str = ""
    type: str = ""
    category: str | None = None
    detail: str = ""
    ai_needs: list[dict] = Field(default_factory=list)
    ai_urgency: int | None = Field(default=None, ge=1, le=5)
    ai_tags: list[str] = Field(default_factory=list)
    month: str | None = None
    strategy: float | None = Field(default=None, ge=0, le=1)


@router.post("/match/preview")
def match_preview(body: MatchPreviewIn, db: Session = Depends(get_db)):
    """요청 등록 전(또는 기존 열린 요청에 대해) 현재 보유 자원 전체의 자격·적합도를 실시간 시뮬레이션."""
    month = _month(body.month)
    mask = masked(db, False)
    ctx = MatchContext.build(db, month=month, with_vectors=body.request_id is not None)
    cat_labels = catalog.category_labels(db)

    if body.request_id is not None:
        if body.request_id not in ctx.requests:
            raise HTTPException(404, "열린 요청을 찾을 수 없습니다")
        req = ctx.requests[body.request_id]
    else:
        if body.person_id is not None:
            if body.person_id not in ctx.persons:
                raise HTTPException(404, "대상자를 찾을 수 없습니다")
            pid = body.person_id
        else:
            pid = -1
            ctx.persons[pid] = Person(id=pid, name="신규 대상자",
                                      protection_class=body.protection_class or "일반",
                                      district=(body.district or "").strip())
        req_type = ""
        if body.type:
            norm = catalog.normalize_type(db, body.type)
            if not norm:
                raise HTTPException(422, f"유형은 {catalog.type_codes(db)} 중 하나")
            req_type = norm
        elif body.ai_needs:
            req_type = str(body.ai_needs[0].get("type") or "")
        req = Request(
            id=-1, person_id=pid, type=req_type, category=body.category or None,
            detail=body.detail or "", requested_at=ctx.today, month=month, status="open",
            ai_status="done" if body.ai_needs else "none",
            ai_needs=body.ai_needs or [], ai_urgency=body.ai_urgency, ai_tags=body.ai_tags or [],
        )

    w = effective_weights(ctx.settings, body.strategy)
    rf = request_factors(ctx, req)
    items: list[dict] = []
    for res in ctx.resources.values():
        if res.qty_remaining <= 0 and not ctx.draft_qty_by_resource.get(res.id):
            continue
        violations = el.check(ctx, req, res)
        sc = score_pair(ctx, req, res, w, rf)
        res_out = ser.resource_out(res, mask, ctx, cat_labels=cat_labels)
        items.append({
            "resource": res_out,
            "eligible": not violations,
            "overridable": all(v.overridable for v in violations),
            "violations": [v.to_dict() for v in violations],
            **sc,
        })

    items.sort(key=lambda x: (
        not x["eligible"],
        not x["overridable"],
        -x["score"],
        not x["resource"]["expiring_soon"],
        x["resource"]["id"],
    ))
    return {
        "month": ctx.month,
        "matched_types": sorted(t for t in el.request_types(req) if t),
        "summary": {
            "eligible": sum(1 for x in items if x["eligible"]),
            "overridable": sum(1 for x in items if not x["eligible"] and x["overridable"]),
            "total": len(items),
        },
        "items": items,
    }


# ---------------- 초안 ----------------
class DraftIn(BaseModel):
    request_id: int
    resource_id: int
    qty: int = 1
    rule_override_note: str = ""
    month: str | None = None


class DraftPatch(BaseModel):
    qty: int | None = None
    rule_override_note: str | None = None


class MoveIn(BaseModel):
    request_id: int
    rule_override_note: str = ""


@router.post("/allocations/drafts")
def draft_create(body: DraftIn, request: HttpRequest, db: Session = Depends(get_db)):
    try:
        a = svc.create_draft(db, body.request_id, body.resource_id, body.qty, rule_override_note=body.rule_override_note,
                             month=_month(body.month), actor=actor(request))
    except svc.AllocationError as e:
        db.rollback()
        return _alloc_error(e)
    db.commit()
    return ser.allocation_out(a, masked(db))


@router.patch("/allocations/drafts/{draft_id}")
def draft_update(draft_id: int, body: DraftPatch, request: HttpRequest, db: Session = Depends(get_db)):
    try:
        a = svc.update_draft(db, draft_id, body.qty, body.rule_override_note, actor(request))
    except svc.AllocationError as e:
        db.rollback()
        return _alloc_error(e)
    db.commit()
    return ser.allocation_out(a, masked(db))


@router.post("/allocations/drafts/{draft_id}/move")
def draft_move(draft_id: int, body: MoveIn, request: HttpRequest, db: Session = Depends(get_db)):
    try:
        a = svc.move_draft(db, draft_id, body.request_id, body.rule_override_note, actor(request))
    except svc.AllocationError as e:
        db.rollback()
        return _alloc_error(e)
    db.commit()
    return ser.allocation_out(a, masked(db))


@router.delete("/allocations/drafts/{draft_id}")
def draft_delete(draft_id: int, request: HttpRequest, db: Session = Depends(get_db)):
    try:
        svc.delete_draft(db, draft_id, actor(request))
    except svc.AllocationError as e:
        db.rollback()
        return _alloc_error(e)
    db.commit()
    return {"ok": True}


class CommitIn(BaseModel):
    draft_ids: list[int] | None = None
    month: str | None = None
    expected_versions: dict[int, int] | None = None
    all_or_nothing: bool = False


@router.post("/allocations/commit")
def commit(body: CommitIn, request: HttpRequest, db: Session = Depends(get_db)):
    out = svc.commit(db, body.draft_ids, body.month, body.expected_versions, actor(request), body.all_or_nothing)
    db.commit()
    if out["confirmed"]:
        backup.make_backup(reason="commit", min_interval=300)
        from ..ai.queue import broker
        broker.publish({"type": "allocations_changed", "ids": out["confirmed"]})
    return out


@router.post("/allocations/{allocation_id}/cancel")
def cancel(allocation_id: int, request: HttpRequest, reason: str = "", db: Session = Depends(get_db)):
    try:
        a = svc.cancel_confirmed(db, allocation_id, reason, actor(request))
    except svc.AllocationError as e:
        db.rollback()
        return _alloc_error(e)
    db.commit()
    return ser.allocation_out(a, masked(db))


@router.post("/allocations/{allocation_id}/deliver")
def deliver(allocation_id: int, db: Session = Depends(get_db)):
    a = db.get(Allocation, allocation_id)
    if a is None or a.status not in ("confirmed", "delivered"):
        raise HTTPException(404, "확정된 배부를 찾을 수 없습니다")
    a.status = "delivered"
    db.commit()
    return ser.allocation_out(a, masked(db))


# ---------------- 자동 배치 ----------------
class AutopilotIn(BaseModel):
    month: str | None = None
    strategy: float | None = Field(default=None, ge=0, le=1)
    resource_ids: list[int] | None = None
    types: list[str] | None = None
    solver: str = "flow"
    replace_ai_drafts: bool = True


@router.post("/match/autopilot")
def run_autopilot(body: AutopilotIn, request: HttpRequest, db: Session = Depends(get_db)):
    out = autopilot.run(db, body.month, body.strategy, body.resource_ids, body.types, body.solver,
                        body.replace_ai_drafts, actor(request))
    db.commit()
    return out


@router.get("/batches/{batch_id}/acceptance")
def acceptance(batch_id: int, db: Session = Depends(get_db)):
    try:
        return autopilot.batch_acceptance(db, batch_id)
    except svc.AllocationError as e:
        raise HTTPException(404, str(e)) from e
