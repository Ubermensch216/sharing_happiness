"""AI 자동 배치: 최적화 결과를 proposal_batch + 초안(source=ai)으로 저장한다."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..ai import explain
from ..db.models import Allocation, ProposalBatch
from ..matching.context import MatchContext
from ..matching.engine import evaluate_pair, evaluate_person_pair
from ..matching.optimizer import autopilot_plan
from . import allocation as svc
from . import audit


def run(s: Session, month: str | None = None, strategy: float | None = None, resource_ids: list[int] | None = None,
        types: list[str] | None = None, solver: str = "flow", replace_ai_drafts: bool = True,
        actor: str = "local", include_general: bool = False) -> dict:
    month = config.default_month(month)
    if replace_ai_drafts:
        old = list(s.scalars(select(Allocation).where(Allocation.status == "draft", Allocation.source == "ai",
                                                      Allocation.month == month)))
        for a in old:
            s.delete(a)
        s.flush()
    ctx = MatchContext.build(s, month=month)
    plan = autopilot_plan(ctx, strategy, resource_ids, types, solver, include_general=include_general)

    batch = ProposalBatch(params={"resource_ids": resource_ids, "types": types, "solver": plan["solver"],
                                  "include_general": include_general},
                          strategy=plan["strategy"], month=month, stats={})
    s.add(batch)
    s.flush()

    created, skipped = [], []
    for p in plan["pairs"]:
        try:
            if p.request_id is not None:
                ev = evaluate_pair(ctx, p.request_id, p.resource_id, plan["strategy"])
                a = svc.create_draft(s, p.request_id, p.resource_id, source="ai", batch_id=batch.id, ctx=ctx,
                                     strategy=plan["strategy"], actor=actor, precomputed=ev)
                a.reason_text = explain.rule_text(ctx.persons[a.person_id], ctx.requests[p.request_id],
                                                  ctx.resources[p.resource_id], ev)
            else:
                ev = evaluate_person_pair(ctx, p.person_id, p.resource_id, plan["strategy"])
                a = svc.create_draft(s, None, p.resource_id, source="ai", batch_id=batch.id, ctx=ctx,
                                     strategy=plan["strategy"], actor=actor, precomputed=ev, person_id=p.person_id)
                a.reason_text = explain.rule_text_general(ctx.persons[a.person_id], ev)
            created.append(a)
        except svc.AllocationError as e:   # 이론상 발생하지 않음(제약 사전 반영) — 방어적 기록
            skipped.append({"request_id": p.request_id, "person_id": p.person_id, "resource_id": p.resource_id, "reason": str(e)})

    total = sum(a.score or 0 for a in created)
    req_cnt = sum(1 for a in created if a.request_id is not None)
    gen_cnt = len(created) - req_cnt
    batch.stats = {
        "assigned": len(created), "assigned_requests": req_cnt, "assigned_general": gen_cnt,
        "skipped": len(skipped), "total_score": round(total, 1),
        "avg_score": round(total / len(created), 1) if created else 0.0, "solver": plan["solver"],
        "candidate_pairs": plan["candidate_pairs"], "elapsed_ms": plan["elapsed_ms"],
        "open_requests": len(ctx.requests),
        "resources_used": len({a.resource_id for a in created}),
    }
    audit.log(s, "autopilot.run", "proposal_batch", batch.id, after=batch.stats, actor=actor)
    s.flush()
    return {"batch_id": batch.id, "stats": batch.stats, "draft_ids": [a.id for a in created], "skipped": skipped}


def batch_acceptance(s: Session, batch_id: int) -> dict:
    """AI 제안 품질 KPI: 그대로 유지(수락) / 수정 / 거절(삭제) 비율."""
    b = s.get(ProposalBatch, batch_id)
    if b is None:
        raise svc.AllocationError("배치를 찾을 수 없습니다")
    rows = list(s.scalars(select(Allocation).where(Allocation.batch_id == batch_id)))
    kept = sum(1 for a in rows if a.source == "ai" and a.status in ("draft", "confirmed", "delivered"))
    modified = sum(1 for a in rows if a.source == "ai_modified")
    assigned = b.stats.get("assigned", 0)
    rejected = max(0, assigned - kept - modified)
    return {"batch_id": batch_id, "assigned": assigned, "kept": kept, "modified": modified, "rejected": rejected,
            "acceptance_rate": round(kept / assigned, 3) if assigned else None,
            "confirmed": sum(1 for a in rows if a.status == "confirmed")}
