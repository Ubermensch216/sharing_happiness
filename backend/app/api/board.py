"""매칭 보드: 보드 데이터, 후보 산출, 초안·확정, 자동 배치."""
from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..db.models import Allocation
from ..matching.context import MatchContext
from ..matching.engine import candidates_for_request, candidates_for_resource
from ..services import allocation as svc
from ..services import autopilot, backup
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
    resources = [ser.resource_out(r, mask, ctx) for r in ctx.resources.values()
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
