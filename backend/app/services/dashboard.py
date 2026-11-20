"""대시보드 현황 집계와 월별 요약 브리핑 생성."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..api import serializers as ser
from ..db.models import Allocation, ProposalBatch, Request, Resource
from ..matching import eligibility as el
from ..matching.context import DONE, MatchContext
from . import autopilot, catalog


def build_dashboard(db: Session, month: str | None = None) -> dict:
    ctx = MatchContext.build(db, month=month, with_vectors=False)
    m = ctx.month
    reqs = list(ctx.requests.values())
    waits = sorted(((max(0, (ctx.today - r.requested_at).days) if r.requested_at else 0, r) for r in reqs), key=lambda x: -x[0])
    long_wait = [ser.request_out(r, ctx.persons[r.person_id], ctx.today) for w, r in waits if w >= 60][:10]
    conf = list(db.scalars(select(Allocation).where(Allocation.status.in_(DONE), Allocation.month == m)))

    by_type: dict[str, dict] = defaultdict(lambda: {"count": 0, "amount": 0})
    for a in conf:
        by_type[a.type]["count"] += 1
        by_type[a.type]["amount"] += a.amount

    demand: dict[str, int] = defaultdict(int)
    for r in reqs:
        demand[r.type] += 1
    supply: dict[str, int] = defaultdict(int)
    for r in ctx.resources.values():
        if r.expires_at is None or r.expires_at >= ctx.today:
            supply[r.type] += ctx.stock_left(r.id)

    type_names = catalog.type_names(db)
    cat_labels = catalog.category_labels(db)
    demand_supply = [{"type": t, "name": name, "open_requests": demand.get(t, 0), "stock": supply.get(t, 0)}
                     for t, name in type_names.items()]
    expiring = [ser.resource_out(r, ctx, cat_labels=cat_labels)
                for r in ctx.resources.values() if el.is_expiring_soon(ctx, r) and r.qty_remaining > 0]
    expired = sum(1 for r in ctx.resources.values() if r.expires_at and r.expires_at < ctx.today and r.qty_remaining > 0)
    low = [ser.resource_out(r, ctx, cat_labels=cat_labels) for r in ctx.resources.values()
           if 0 < r.qty_remaining <= max(1, round(r.qty_total * 0.2))][:10]
    review_n = (
        (db.scalar(select(func.count()).select_from(Request).where(Request.review_reason != "", Request.reviewed.is_(False))) or 0)
        + (db.scalar(select(func.count()).select_from(Resource).where(Resource.review_reason != "", Resource.reviewed.is_(False))) or 0)
    )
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
        "counts": {
            "open_requests": len(reqs),
            "resources_with_stock": sum(1 for r in ctx.resources.values() if r.qty_remaining > 0),
            "confirmed_this_month": len(conf), "amount_this_month": total_amount, "review": review_n,
        },
        "by_type": [{"type": t, "name": type_names.get(t, t), **v} for t, v in by_type.items()],
        "demand_supply": demand_supply, "long_waiters": long_wait, "expiring": expiring, "expired_count": expired,
        "low_stock": low, "ai_acceptance": kpi, "briefing": {"lines": lines, "source": "rules"},
    }
