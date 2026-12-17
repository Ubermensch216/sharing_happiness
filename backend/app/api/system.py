"""설정·코드표·감사로그·대시보드·AI 검토함·백업·SSE."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from .. import config
from ..ai.queue import broker
from ..codes import type_of_category
from ..db.models import AuditLog, Request, Resource
from ..services import audit, backup, catalog, dashboard as dashboard_svc
from ..services.settings import get_settings, update_settings
from . import serializers as ser
from .deps import actor, get_db

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health():
    return {"ok": True, "today": config.today().isoformat(), "ai_enabled": config.AI_ENABLED, "version": "1.0.0"}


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
def review_list(db: Session = Depends(get_db)):
    reqs = db.execute(select(Request).where(Request.review_reason != "", Request.reviewed.is_(False))
                      .order_by(Request.id)).scalars().all()
    ress = db.scalars(select(Resource).where(Resource.review_reason != "", Resource.reviewed.is_(False)).order_by(Resource.id)).all()
    cat_labels = catalog.category_labels(db)
    type_icons = catalog.type_icons(db)
    items = [{"kind": "request", "id": r.id, "reason": ser.humanize_review_reason(r.review_reason, cat_labels),
              "detail": ser.request_out(r, r.person, cat_labels=cat_labels, type_icons=type_icons)} for r in reqs]
    items += [{"kind": "resource", "id": r.id, "reason": ser.humanize_review_reason(r.review_reason, cat_labels),
               "detail": ser.resource_out(r, cat_labels=cat_labels, type_icons=type_icons)} for r in ress]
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
            r.type = catalog.type_of_category(db, r.ai_category) or r.type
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
def dashboard(month: str | None = None, db: Session = Depends(get_db)):
    return dashboard_svc.build_dashboard(db, month)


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
