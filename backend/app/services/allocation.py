"""초안(draft) 생성·이동·취소와 확정(commit) 트랜잭션."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import config
from ..db.models import Allocation, Request, Resource
from ..matching import eligibility as el
from ..matching.context import DONE, MatchContext
from ..matching.engine import evaluate_pair, evaluate_person_pair
from . import audit


class AllocationError(Exception):
    """규칙상 불가능한 배정 (재고 없음, 만료 등)."""

    def __init__(self, message: str, violations: list[dict] | None = None):
        super().__init__(message)
        self.violations = violations or []


class OverrideRequired(AllocationError):
    """예외 허용 가능한 규칙 위반 — 사유(rule_override_note)를 받아 재시도해야 한다."""


def _snapshot(res: Resource) -> dict[str, Any]:
    return {"type": res.type, "category": res.category, "description": res.description,
            "donor_name": res.donor.name if res.donor else "", "unit_price": res.unit_price}


def recompute_resource_allocated(s: Session, resource_ids: Iterable[int] | None = None) -> None:
    """확정·배부완료 allocation 합계로 Resource.qty_allocated 를 재계산(불일치 원천 차단)."""
    ids = list(resource_ids) if resource_ids is not None else None
    q = select(Allocation.resource_id, Allocation.qty).where(
        Allocation.status.in_(DONE), Allocation.resource_id.is_not(None))
    if ids is not None:
        if not ids:
            return
        q = q.where(Allocation.resource_id.in_(ids))
    sums: dict[int, int] = defaultdict(int)
    for rid, qty in s.execute(q):
        sums[rid] += qty
    res_q = select(Resource).where(Resource.id.in_(ids)) if ids is not None else select(Resource)
    for r in s.scalars(res_q):
        r.qty_allocated = sums.get(r.id, 0)
    s.flush()


def sync_request_status(s: Session, req: Request) -> None:
    """요청에 연결된 확정·배부완료 배부 유형을 기준으로 open/matched/fulfilled 상태를 동기화."""
    s.flush()
    covered = {a.type for a in s.scalars(select(Allocation).where(
        Allocation.request_id == req.id, Allocation.status.in_(DONE)))}
    if not covered:
        req.status = "open"
    else:
        # 등록 유형 + AI가 추출한 다른 요청 유형까지 모두 충족되면 fulfilled, 일부만이면 matched(계속 후보)
        req.status = "fulfilled" if el.request_types(req) <= covered else "matched"


def create_draft(s: Session, request_id: int | None, resource_id: int, qty: int = 1, source: str = "manual",
                 rule_override_note: str = "", batch_id: int | None = None, month: str | None = None,
                 strategy: float | None = None, ctx: MatchContext | None = None, actor: str = "local",
                 precomputed: dict | None = None, person_id: int | None = None) -> Allocation:
    if qty < 1:
        raise AllocationError("수량은 1 이상이어야 합니다")
    ctx = ctx or MatchContext.build(s, month=month)
    if resource_id not in ctx.resources:
        raise AllocationError("존재하지 않는 자원입니다")
    res = ctx.resources[resource_id]
    if request_id is not None:
        if request_id not in ctx.requests:
            raise AllocationError("열린 요청이 아닙니다", [{"code": "REQUEST_CLOSED", "message": "처리되었거나 없는 요청", "overridable": False}])
        req = ctx.requests[request_id]
        pid, member_id = req.person_id, req.member_id
        ev = precomputed or evaluate_pair(ctx, request_id, resource_id, strategy)
    else:
        if person_id is None:
            raise AllocationError("요청 또는 대상자를 지정하세요")
        req = None
        pid, member_id = person_id, None
        ev = precomputed or evaluate_person_pair(ctx, pid, resource_id, strategy)
    violations = list(ev["violations"])
    if qty > ctx.stock_left(resource_id) and not any(v["code"] == "NO_STOCK" for v in violations):
        violations.append({"code": "NO_STOCK", "message": f"남은 재고({ctx.stock_left(resource_id)})보다 많습니다", "overridable": False})
    hard = [v for v in violations if not v["overridable"]]
    if hard:
        raise AllocationError(hard[0]["message"], violations)
    if violations and not rule_override_note.strip():
        raise OverrideRequired("규칙 예외 사유가 필요합니다", violations)

    breakdown = {"factors": ev["factors"], "contrib": ev["contrib"], "chips": ev["chips"],
                 "category_match": ev["category_match"], "cosine": ev["cosine"], "version": config.SCORE_VERSION}
    if req is None:
        breakdown["mode"] = "general"
    a = Allocation(
        resource_id=res.id, request_id=req.id if req else None, person_id=pid, member_id=member_id, qty=qty,
        amount=qty * res.unit_price, status="draft", source=source, score=ev["score"],
        score_breakdown=breakdown,
        rule_override_note=rule_override_note.strip(), violations=[v["code"] for v in violations],
        batch_id=batch_id, month=ctx.month, created_by=actor, **_snapshot(res),
    )
    s.add(a)
    s.flush()
    ctx.add_draft(pid, res.type, req.id if req else None, res.id, qty)
    audit.log(s, "draft.create", "allocation", a.id, after={"request_id": request_id, "person_id": pid,
                                                           "resource_id": resource_id, "source": source,
                                                           "violations": a.violations}, actor=actor)
    return a


def get_draft(s: Session, draft_id: int) -> Allocation:
    a = s.get(Allocation, draft_id)
    if a is None or a.status != "draft":
        raise AllocationError("초안을 찾을 수 없습니다")
    return a


def delete_draft(s: Session, draft_id: int, actor: str = "local") -> None:
    a = get_draft(s, draft_id)
    audit.log(s, "draft.delete", "allocation", a.id, before={"source": a.source, "person_id": a.person_id,
                                                           "resource_id": a.resource_id}, actor=actor)
    s.delete(a)
    s.flush()


def update_draft(s: Session, draft_id: int, qty: int | None = None, rule_override_note: str | None = None,
                 actor: str = "local") -> Allocation:
    a = get_draft(s, draft_id)
    if qty is not None:
        if qty < 1:
            raise AllocationError("수량은 1 이상이어야 합니다")
        ctx = MatchContext.build(s, month=a.month, exclude_alloc_ids={a.id})
        if a.resource_id and qty > ctx.stock_left(a.resource_id):
            raise AllocationError(f"남은 재고({ctx.stock_left(a.resource_id)})보다 많습니다",
                                  [{"code": "NO_STOCK", "message": "재고 부족", "overridable": False}])
        a.qty = qty
        a.amount = qty * a.unit_price
    if rule_override_note is not None:
        a.rule_override_note = rule_override_note.strip()
    if a.source == "ai":
        a.source = "ai_modified"
    audit.log(s, "draft.update", "allocation", a.id, after={"qty": a.qty, "note": a.rule_override_note}, actor=actor)
    s.flush()
    return a


def move_draft(s: Session, draft_id: int, new_request_id: int | None = None, rule_override_note: str = "",
               actor: str = "local", new_person_id: int | None = None) -> Allocation:
    """초안을 다른 요청 또는 일반 대상자로 옮긴다. AI 제안이었다면 ai_modified 로 기록."""
    old = get_draft(s, draft_id)
    ctx = MatchContext.build(s, month=old.month, exclude_alloc_ids={old.id})
    src = "ai_modified" if old.source in ("ai", "ai_modified") else "manual"
    rid, qty, batch = old.resource_id, old.qty, old.batch_id
    s.delete(old)
    s.flush()
    new = create_draft(s, new_request_id, rid, qty=qty, source=src, rule_override_note=rule_override_note,
                       batch_id=batch, ctx=ctx, actor=actor, person_id=new_person_id)
    audit.log(s, "draft.move", "allocation", new.id, before={"old_draft": draft_id},
              after={"request_id": new_request_id, "person_id": new_person_id}, actor=actor)
    return new


def list_drafts(s: Session, month: str | None = None) -> list[Allocation]:
    q = select(Allocation).where(Allocation.status == "draft").order_by(Allocation.id)
    if month:
        q = q.where(Allocation.month == month)
    return list(s.scalars(q))


def _validate_commit_draft(ctx: MatchContext, d: Allocation, req: Request | None, res: Resource | None,
                           versions: dict[int, int], touched_resources: set[int]) -> list[dict]:
    if res is None or (d.request_id is not None and req is None) or (d.request_id is None and d.person_id not in ctx.persons):
        return [{"code": "MISSING", "message": "자원 또는 요청/대상자가 삭제되었습니다", "overridable": False}]
    problems: list[dict] = []
    if d.resource_id in versions and versions[d.resource_id] != res.version and d.resource_id not in touched_resources:
        problems.append({"code": "VERSION_CONFLICT", "message": "다른 사용자가 이 자원을 변경했습니다. 카드를 다시 계산하세요", "overridable": False})
    if d.qty > ctx.stock_left(res.id):
        problems.append({"code": "NO_STOCK", "message": "확정 시점에 재고가 부족합니다", "overridable": False})
    ctx.month = d.month
    raw_violations = el.check(ctx, req, res) if req is not None else el.check_person(ctx, d.person_id, res)
    for v in raw_violations:
        if v.code in ("NO_STOCK", "REQUEST_DRAFTED", "DUPLICATE_TYPE_DRAFT"):
            continue
        if v.overridable and d.rule_override_note.strip():
            continue
        problems.append(v.to_dict())
    return problems


def _acquire_write_lock(s: Session) -> None:
    """SQLite 동시 커밋 시 읽기 스냅샷 경합(초과 배정)을 막기 위해 쓰기 락(RESERVED)을 먼저 확보한다."""
    bind = s.get_bind()
    if bind is None or bind.dialect.name != "sqlite":
        return
    s.execute(text("UPDATE setting SET value = value WHERE key = 'schema_version'"))


def commit(s: Session, draft_ids: list[int] | None = None, month: str | None = None,
           expected_versions: dict[int, int] | None = None, actor: str = "local",
           all_or_nothing: bool = False) -> dict[str, Any]:
    """초안을 확정. 확정 시점에 쓰기 락을 먼저 잡고 재고·규칙을 다시 검증한다."""
    _acquire_write_lock(s)
    q = select(Allocation).where(Allocation.status == "draft").order_by(Allocation.id)
    if draft_ids is not None:
        q = q.where(Allocation.id.in_(draft_ids))
    if month:
        q = q.where(Allocation.month == month)
    drafts = list(s.scalars(q))
    if not drafts:
        return {"confirmed": [], "conflicts": []}
    ctx = MatchContext.build(s, month=month or drafts[0].month, exclude_alloc_ids={d.id for d in drafts})
    today = config.today()
    versions = expected_versions or {}
    confirmed: list[int] = []
    conflicts: list[dict] = []
    touched_resources: set[int] = set()

    for d in drafts:
        res = ctx.resources.get(d.resource_id) if d.resource_id else None
        req = s.get(Request, d.request_id) if d.request_id else None
        problems = _validate_commit_draft(ctx, d, req, res, versions, touched_resources)
        if problems:
            conflicts.append({"draft_id": d.id, "problems": problems})
            continue
        assert res is not None
        d.status = "confirmed"
        d.confirmed_at = datetime.now()
        d.allocate_date = today
        res.version += 1
        touched_resources.add(res.id)
        ctx.add_done(d.person_id, d.type, today, d.amount, res.id, d.qty, d.month)
        ctx.draft_by_person_type.pop((d.person_id, d.type), None)
        confirmed.append(d.id)
        if req is not None:
            sync_request_status(s, req)

    if all_or_nothing and conflicts:
        s.rollback()
        return {"confirmed": [], "conflicts": conflicts, "rolled_back": True}
    recompute_resource_allocated(s, touched_resources)
    if confirmed:
        audit.log(s, "allocation.commit", "allocation", None, after={"ids": confirmed, "conflicts": len(conflicts)}, actor=actor)
    s.flush()
    return {"confirmed": confirmed, "conflicts": conflicts}


def batch_confirm(s: Session, request_id: int | None, items: list[dict[str, Any]], rule_override_note: str = "",
                  month: str | None = None, actor: str = "local", person_id: int | None = None) -> list[Allocation]:
    """요청 1건(또는 요청 없는 대상자)에 여러 자원을 단일 트랜잭션으로 원자적 일괄 확정(하나라도 실패하면 전체 롤백)."""
    if not items:
        raise AllocationError("배정할 자원을 하나 이상 선택하세요")
    _acquire_write_lock(s)
    month = config.default_month(month)
    ctx = MatchContext.build(s, month=month)
    if request_id is not None:
        if request_id not in ctx.requests:
            raise AllocationError("열린 요청이 아닙니다", [{"code": "REQUEST_CLOSED", "message": "처리되었거나 없는 요청", "overridable": False}])
        req: Request | None = ctx.requests[request_id]
        pid, member_id = req.person_id, req.member_id
    else:
        if person_id is None or person_id not in ctx.persons:
            raise AllocationError("대상자를 찾을 수 없습니다")
        req = None
        pid, member_id = person_id, None
    today = config.today()
    note = rule_override_note.strip()
    created: list[Allocation] = []
    touched_resources: set[int] = set()
    try:
        for item in items:
            rid = int(item["resource_id"])
            qty = int(item.get("qty", 1))
            exp_ver = item.get("expected_version")
            if qty < 1:
                raise AllocationError("수량은 1 이상이어야 합니다")
            if rid not in ctx.resources:
                raise AllocationError("존재하지 않는 자원입니다")
            res = ctx.resources[rid]
            if exp_ver is not None and int(exp_ver) != res.version and rid not in touched_resources:
                raise AllocationError("다른 사용자가 이 자원을 변경했습니다. 카드를 다시 계산하세요",
                                      [{"code": "VERSION_CONFLICT", "message": "다른 사용자가 이 자원을 변경했습니다", "overridable": False}])
            ev = evaluate_pair(ctx, request_id, rid) if req is not None else evaluate_person_pair(ctx, pid, rid)
            violations = [v for v in ev["violations"] if v["code"] != "REQUEST_DRAFTED"]
            if qty > ctx.stock_left(rid) and not any(v["code"] == "NO_STOCK" for v in violations):
                violations.append({"code": "NO_STOCK", "message": f"남은 재고({ctx.stock_left(rid)})보다 많습니다", "overridable": False})
            hard = [v for v in violations if not v["overridable"]]
            if hard:
                raise AllocationError(hard[0]["message"], violations)
            if violations and not note:
                raise OverrideRequired("규칙 예외 사유가 필요합니다", violations)
            breakdown = {"factors": ev["factors"], "contrib": ev["contrib"], "chips": ev["chips"],
                         "category_match": ev["category_match"], "cosine": ev["cosine"], "version": config.SCORE_VERSION}
            if req is None:
                breakdown["mode"] = "general"
            a = Allocation(
                resource_id=res.id, request_id=req.id if req else None, person_id=pid, member_id=member_id, qty=qty,
                amount=qty * res.unit_price, status="confirmed", source="manual", score=ev["score"],
                score_breakdown=breakdown,
                rule_override_note=note, violations=[v["code"] for v in violations],
                month=month, allocate_date=today, confirmed_at=datetime.now(), created_by=actor, **_snapshot(res),
            )
            s.add(a)
            s.flush()
            res.version += 1
            touched_resources.add(res.id)
            ctx.add_done(pid, res.type, today, a.amount, res.id, qty, month)
            created.append(a)
        recompute_resource_allocated(s, touched_resources)
        if req is not None:
            sync_request_status(s, req)
        audit.log(s, "allocation.commit", "allocation", None,
                  after={"ids": [a.id for a in created], "person_id": pid, "request_id": request_id, "conflicts": 0},
                  actor=actor)
        s.flush()
    except Exception:
        s.rollback()
        raise
    return created


def cancel_confirmed(s: Session, allocation_id: int, reason: str = "", actor: str = "local") -> Allocation:
    a = s.get(Allocation, allocation_id)
    if a is None or a.status not in DONE:
        raise AllocationError("확정된 배부를 찾을 수 없습니다")
    before = {"status": a.status, "resource_id": a.resource_id, "request_id": a.request_id}
    a.status = "cancelled"
    a.rule_override_note = (a.rule_override_note + f" [취소: {reason}]").strip()
    s.flush()
    if a.resource_id:
        recompute_resource_allocated(s, [a.resource_id])
        r = s.get(Resource, a.resource_id)
        if r is not None:
            r.version += 1
    if a.request_id:
        req = s.get(Request, a.request_id)
        if req is not None and req.status in ("fulfilled", "matched"):
            sync_request_status(s, req)
    audit.log(s, "allocation.cancel", "allocation", a.id, before=before, after={"reason": reason}, actor=actor)
    s.flush()
    return a
