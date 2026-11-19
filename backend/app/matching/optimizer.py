"""자동 배치 최적화.

제약: 자원별 잔여 재고, 사람별 월 최대 잔여, (사람,유형)당 1건, 쿨다운/유통기한 등 자격 필터 통과쌍만.
- flow  : networkx max_flow_min_cost — 배정 건수를 최대화한 뒤 총점을 최대화(전역 최적)
- greedy: 희소 자원 우선 탐욕 — flow 실패·미설치 시 폴백. 이미 배정받은 사람 점수에 감쇠(공평 모드)
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from . import eligibility as el
from .context import MatchContext
from .scoring import effective_weights, request_factors, score_pair


@dataclass
class Pair:
    request_id: int
    person_id: int
    resource_id: int
    type: str
    score: float


def build_pairs(ctx: MatchContext, weights: dict, resource_ids: set[int] | None, types: set[str] | None,
                min_score: float) -> list[Pair]:
    rfs = {rid: request_factors(ctx, r) for rid, r in ctx.requests.items()}
    pairs: list[Pair] = []
    for res in ctx.resources.values():
        if resource_ids is not None and res.id not in resource_ids:
            continue
        if types and res.type not in types:
            continue
        if ctx.stock_left(res.id) <= 0:
            continue
        for rid, req in ctx.requests.items():
            if el.check(ctx, req, res):
                continue
            sc = score_pair(ctx, req, res, weights, rfs[rid])["score"]
            if sc >= min_score:
                pairs.append(Pair(rid, req.person_id, res.id, res.type, sc))
    return pairs


def _resource_priority(ctx: MatchContext, pairs: list[Pair]) -> dict[int, tuple]:
    """처리 순서: 유통기한 임박 → 후보가 적은 자원(희소) → 큰 재고."""
    cnt: dict[int, int] = {}
    for p in pairs:
        cnt[p.resource_id] = cnt.get(p.resource_id, 0) + 1
    out = {}
    for rid in cnt:
        res = ctx.resources[rid]
        days = el.expiry_days(ctx, res)
        soon = 0 if (days is not None and days <= int(ctx.settings["expiry_soon_days"])) else 1
        out[rid] = (soon, cnt[rid] / max(1, ctx.stock_left(rid)), rid)
    return out


def solve_greedy(ctx: MatchContext, pairs: list[Pair], fair_decay: float) -> list[Pair]:
    by_res: dict[int, list[Pair]] = {}
    for p in pairs:
        by_res.setdefault(p.resource_id, []).append(p)
    prio = _resource_priority(ctx, pairs)
    cap = int(ctx.settings["max_monthly_allocations"])
    month_used: dict[int, int] = {}
    taken_pt: set[tuple[int, str]] = set()
    got: dict[int, int] = {}
    chosen: list[Pair] = []
    for rid in sorted(by_res, key=lambda r: prio[r]):
        left = ctx.stock_left(rid)
        while left > 0:
            best, best_val = None, -1.0
            for p in by_res[rid]:
                if (p.person_id, p.type) in taken_pt:
                    continue
                if ctx.person_month_count(p.person_id) + month_used.get(p.person_id, 0) >= cap:
                    continue
                val = p.score * (fair_decay ** got.get(p.person_id, 0))
                if val > best_val:
                    best, best_val = p, val
            if best is None:
                break
            chosen.append(best)
            taken_pt.add((best.person_id, best.type))
            month_used[best.person_id] = month_used.get(best.person_id, 0) + 1
            got[best.person_id] = got.get(best.person_id, 0) + 1
            by_res[rid] = [p for p in by_res[rid] if p.request_id != best.request_id or p.resource_id != rid]
            left -= 1
    return chosen


def solve_flow(ctx: MatchContext, pairs: list[Pair]) -> list[Pair]:
    import networkx as nx

    cap = int(ctx.settings["max_monthly_allocations"])
    best: dict[tuple[int, int], Pair] = {}   # (resource, person) 당 최고 점수 요청 1개만
    for p in pairs:
        k = (p.resource_id, p.person_id)
        if k not in best or p.score > best[k].score:
            best[k] = p
    G = nx.DiGraph()
    for rid in {p.resource_id for p in best.values()}:
        G.add_edge("S", ("R", rid), capacity=ctx.stock_left(rid), weight=0)
    persons = set()
    for (rid, pid), p in best.items():
        pt = ("PT", pid, p.type)
        G.add_edge(("R", rid), pt, capacity=1, weight=-int(round(p.score * 100)))
        G.add_edge(pt, ("P", pid), capacity=1, weight=0)
        persons.add(pid)
    for pid in persons:
        left = max(0, cap - ctx.person_month_count(pid))
        G.add_edge(("P", pid), "T", capacity=left, weight=0)
    if "S" not in G or "T" not in G:
        return []
    # 음수 비용 엣지가 있으므로 (비용 + 상수) 로 이동: 각 경로는 정확히 R→PT 엣지를 1번 지남
    shift = max((-d["weight"] for _, _, d in G.edges(data=True) if d["weight"] < 0), default=0)
    for u, v, d in G.edges(data=True):
        if isinstance(u, tuple) and u[0] == "R" and isinstance(v, tuple) and v[0] == "PT":
            d["weight"] += shift
    flow = nx.max_flow_min_cost(G, "S", "T")
    chosen: list[Pair] = []
    for (rid, pid), p in best.items():
        if flow.get(("R", rid), {}).get(("PT", pid, p.type), 0) > 0:
            chosen.append(p)
    return chosen


def solve(ctx: MatchContext, pairs: list[Pair], strategy: float, solver: str = "flow") -> tuple[list[Pair], str]:
    if solver == "flow":
        try:
            return solve_flow(ctx, pairs), "flow"
        except Exception:  # noqa: BLE001 - 어떤 이유로든 실패하면 탐욕 폴백
            pass
    return solve_greedy(ctx, pairs, fair_decay=1.0 - 0.3 * strategy), "greedy"


def autopilot_plan(ctx: MatchContext, strategy: float | None = None, resource_ids: list[int] | None = None,
                   types: list[str] | None = None, solver: str = "flow") -> dict:
    t0 = time.perf_counter()
    st = ctx.settings["strategy"] if strategy is None else strategy
    weights = effective_weights(ctx.settings, st)
    pairs = build_pairs(ctx, weights, set(resource_ids) if resource_ids else None,
                        set(types) if types else None, float(ctx.settings["min_auto_score"]))
    chosen, used = solve(ctx, pairs, st, solver)
    prio = _resource_priority(ctx, pairs)
    chosen.sort(key=lambda p: (prio.get(p.resource_id, (9, 0, 0)), -p.score, p.request_id))
    return {"pairs": chosen, "candidate_pairs": len(pairs), "solver": used, "strategy": st,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
