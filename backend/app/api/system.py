"""설정·코드표·감사로그·대시보드·AI 검토함·백업·SSE."""
from __future__ import annotations

import asyncio
import json
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from .. import config
from ..ai.queue import broker
from ..codes import TYPES, code_table, type_of_category
from ..db.models import Allocation, AuditLog, ProposalBatch, Request, Resource
from ..matching.context import MatchContext
from ..matching import eligibility as el
from ..services import audit, autopilot, backup, catalog
from ..services.settings import get_settings, update_settings
from . import serializers as ser
from .board import masked
from .deps import actor, get_db

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health():
    return {"ok": True, "today": config.today().isoformat(), "ai_enabled": config.AI_ENABLED,
            "version": "1.0.0"}


@router.get("/codes")
def codes(db: Session = Depends(get_db)):
    """코드표. 자원 유형·세부분류·보호구분·행정동은 DB(설정)에서 가져온다."""
    return catalog.code_table(db)


# ---------------- 설정 ----------------
@router.get("/settings")
def settings_get(db: Session = Depends(get_db)):
    return get_settings(db)


@router.put("/settings")
def settings_put(patch: dict, request: HttpRequest, db: Session = Depends(get_db)):
    before = get_settings(db)
    try:
        after = update_settings(db, patch)
    except (ValueError, TypeError) as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    audit.log(db, "settings.update", "setting", None, before={k: before[k] for k in patch if k in before},
              after={k: after[k] for k in patch if k in after}, actor=actor(request))
    db.commit()
    return after


# ---------------- 감사로그 ----------------
@router.get("/audit")
def audit_list(action: str = "", page: int = 1, size: int = 100, db: Session = Depends(get_db)):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(desc(AuditLog.id)).offset((page - 1) * size).limit(size))
    return {"total": total, "page": page, "size": size, "items": [
        {"id": a.id, "actor": a.actor, "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
         "before": a.before, "after": a.after, "at": a.at.isoformat(sep=" ", timespec="seconds") if a.at else None} for a in rows]}


# ---------------- AI 검토함 ----------------
@router.get("/review")
def review_list(reveal: bool = False, db: Session = Depends(get_db)):
    mask = masked(db, reveal)
    reqs = db.execute(select(Request).where(Request.review_reason != "", Request.reviewed.is_(False))
                      .order_by(Request.id)).scalars().all()
    ress = db.scalars(select(Resource).where(Resource.review_reason != "", Resource.reviewed.is_(False)).order_by(Resource.id)).all()
    cat_labels = catalog.category_labels(db)
    items = [{"kind": "request", "id": r.id, "reason": ser.humanize_review_reason(r.review_reason, cat_labels), "detail": ser.request_out(r, r.person, mask)} for r in reqs]
    items += [{"kind": "resource", "id": r.id, "reason": ser.humanize_review_reason(r.review_reason, cat_labels), "detail": ser.resource_out(r, mask, cat_labels=cat_labels)} for r in ress]
    return {"count": len(items), "items": items}


@router.post("/review/{kind}/{item_id}/resolve")
def review_resolve(kind: str, item_id: int, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    """action: accept_ai(AI 제안 채택) | keep(원본 유지) — 원본은 사람이 확인한 경우에만 바뀐다."""
    action = body.get("action")
    if action not in ("accept_ai", "keep"):
        raise HTTPException(422, "action 은 accept_ai|keep")
    if kind == "resource":
        r = db.get(Resource, item_id)
        if r is None:
            raise HTTPException(404, "자원을 찾을 수 없습니다")
        before = {"type": r.type, "category": r.category}
        if action == "accept_ai" and r.ai_category:
            r.category = r.ai_category
            r.type = type_of_category(r.ai_category) or r.type
            r.version += 1
        r.reviewed = True
        audit.log(db, "review.resource", "resource", r.id, before=before, after={"type": r.type, "category": r.category, "action": action}, actor=actor(request))
    elif kind == "request":
        q = db.get(Request, item_id)
        if q is None:
            raise HTTPException(404, "요청을 찾을 수 없습니다")
        before = {"type": q.type, "category": q.category}
        if action == "accept_ai" and q.ai_needs:
            q.type, q.category = q.ai_needs[0]["type"], q.ai_needs[0]["category"]
        q.reviewed = True
        audit.log(db, "review.request", "request", q.id, before=before, after={"type": q.type, "category": q.category, "action": action}, actor=actor(request))
    else:
        raise HTTPException(404, "kind 는 request|resource")
    db.commit()
    broker.publish({"type": "review_changed"})
    return {"ok": True}


# ---------------- 대시보드 ----------------
@router.get("/dashboard")
def dashboard(month: str | None = None, reveal: bool = False, db: Session = Depends(get_db)):
    mask = masked(db, reveal)
    ctx = MatchContext.build(db, month=month, with_vectors=False)
    m = ctx.month
    reqs = list(ctx.requests.values())
    waits = sorted(((max(0, (ctx.today - r.requested_at).days) if r.requested_at else 0, r) for r in reqs), key=lambda x: -x[0])
    long_wait = [ser.request_out(r, ctx.persons[r.person_id], mask, ctx.today) for w, r in waits if w >= 60][:10]
    conf = list(db.scalars(select(Allocation).where(Allocation.status.in_(("confirmed", "delivered")), Allocation.month == m)))
    by_type: dict[str, dict] = defaultdict(lambda: {"count": 0, "amount": 0})
    for a in conf:
        by_type[a.type]["count"] += 1
        by_type[a.type]["amount"] += a.amount
    demand: dict[str, int] = defaultdict(int)
    for r in reqs:
        demand[r.type] += 1
    supply: dict[str, int] = defaultdict(int)
    for r in ctx.resources.values():
        supply[r.type] += ctx.stock_left(r.id) if r.expires_at is None or r.expires_at >= ctx.today else 0
    type_names = catalog.type_names(db)
    cat_labels = catalog.category_labels(db)
    demand_supply = [{"type": t, "name": name, "open_requests": demand.get(t, 0), "stock": supply.get(t, 0)} for t, name in type_names.items()]
    expiring = [ser.resource_out(r, mask, ctx, cat_labels=cat_labels) for r in ctx.resources.values() if el.is_expiring_soon(ctx, r) and r.qty_remaining > 0]
    expired = sum(1 for r in ctx.resources.values() if r.expires_at and r.expires_at < ctx.today and r.qty_remaining > 0)
    low = [ser.resource_out(r, mask, ctx, cat_labels=cat_labels) for r in ctx.resources.values()
           if 0 < r.qty_remaining <= max(1, round(r.qty_total * 0.2))][:10]
    review_n = (db.scalar(select(func.count()).select_from(Request).where(Request.review_reason != "", Request.reviewed.is_(False))) or 0) + \
               (db.scalar(select(func.count()).select_from(Resource).where(Resource.review_reason != "", Resource.reviewed.is_(False))) or 0)
    last = db.scalars(select(ProposalBatch).order_by(desc(ProposalBatch.id))).first()
    kpi = autopilot.batch_acceptance(db, last.id) if last else None
    total_amount = sum(a.amount for a in conf)
    lines = [
        f"{m} 확정 {len(conf)}건(합계 {total_amount:,}원), 미해결 요청 {len(reqs)}건이 남아 있습니다.",
        (f"60일 이상 장기 대기 {len(long_wait)}건이 있어 우선 확인이 필요합니다." if long_wait else "60일 이상 장기 대기 요청은 없습니다."),
        (f"유통기한 임박 자원 {len(expiring)}건" + (f", 만료 {expired}건" if expired else "") + "을 먼저 배분하세요."
         if (expiring or expired) else "유통기한 임박 자원은 없습니다."),
    ]
    short = [d["name"] for d in demand_supply if d["open_requests"] > d["stock"]]
    if short:
        lines.append("수요가 재고보다 많은 유형: " + ", ".join(short))
    return {
        "month": m, "today": ctx.today.isoformat(),
        "counts": {"open_requests": len(reqs), "resources_with_stock": sum(1 for r in ctx.resources.values() if r.qty_remaining > 0),
                   "confirmed_this_month": len(conf), "amount_this_month": total_amount, "review": review_n},
        "by_type": [{"type": t, "name": type_names.get(t, t), **v} for t, v in by_type.items()],
        "demand_supply": demand_supply, "long_waiters": long_wait, "expiring": expiring, "expired_count": expired,
        "low_stock": low, "ai_acceptance": kpi, "briefing": {"lines": lines, "source": "rules"},
    }


# ---------------- 백업 ----------------
@router.post("/backup")
def backup_now(request: HttpRequest, db: Session = Depends(get_db)):
    p = backup.make_backup(reason="manual")
    if p is None:
        raise HTTPException(409, "백업할 DB 파일이 없습니다")
    audit.log(db, "backup", "db", None, after={"file": p.name}, actor=actor(request))
    db.commit()
    return {"file": p.name}


@router.get("/backups")
def backups():
    return backup.list_backups()


# ---------------- SSE ----------------
@router.get("/events")
async def events(request: HttpRequest):
    q = broker.subscribe()

    async def gen():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            broker.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
