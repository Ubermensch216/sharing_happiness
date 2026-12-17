"""자동 배치 최적화.

제약: 자원별 잔여 재고, 사람별 월 최대 잔여, (사람,유형)당 1건, 쿨다운/유통기한 등 자격 필터 통과쌍만.
- flow  : 순수 파이썬 Min-Cost Max-Flow(Successive Shortest Path + Johnson 포텐셜) — 배정 건수 최대화 후 총점 최대화
- greedy: 희소 자원 우선 탐욕 — flow 실패 시 폴백. 이미 배정받은 사람 점수에 감쇠(공평 모드)
"""
from __future__ import annotations

import heapq
import time
from dataclasses import dataclass

from . import eligibility as el
from .context import MatchContext, is_dropped, is_member
from .scoring import effective_weights, request_factors, score_pair, score_person


@dataclass
class Pair:
    request_id: int | None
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


def build_general_pairs(ctx: MatchContext, weights: dict, resource_ids: set[int] | None, types: set[str] | None,
                        min_score: float) -> list[Pair]:
    """요청 없는 일반 대상자 중 배분규칙을 통과하고 가중치 점수가 기준 이상인 후보 쌍을 산출."""
    active_pids = [pid for pid, p in ctx.persons.items() if not is_dropped(p) and not is_member(p)]
    pairs: list[Pair] = []
    for res in ctx.resources.values():
        if resource_ids is not None and res.id not in resource_ids:
            continue
        if types and res.type not in types:
            continue
        stock = ctx.stock_left(res.id)
        if stock <= 0:
            continue
        cands: list[tuple[float, int]] = []
        for pid in active_pids:
            if el.check_person(ctx, pid, res):
                continue
            sc = score_person(ctx, pid, res, weights)["score"]
            if sc >= min_score:
                cands.append((sc, pid))
        cands.sort(key=lambda x: (-x[0], x[1]))
        limit = max(stock * 4, 40)
        for sc, pid in cands[:limit]:
            pairs.append(Pair(None, pid, res.id, res.type, sc))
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
            if best.request_id is not None:
                by_res[rid] = [p for p in by_res[rid] if p.request_id != best.request_id]
            else:
                by_res[rid] = [p for p in by_res[rid] if p.person_id != best.person_id]
            left -= 1
    return chosen


def _min_cost_max_flow(n: int, src: int, sink: int, adj: list[list[list[int]]]) -> None:
    """초기 엣지 비용이 모두 0 이상인 그래프에서 Successive Shortest Path(Dijkstra + 포텐셜)로 최소 비용 최대 유량 계산."""
    inf = 1 << 60
    pot = [0] * n
    while True:
        dist = [inf] * n
        prev_v = [-1] * n
        prev_e = [-1] * n
        dist[src] = 0
        pq: list[tuple[int, int]] = [(0, src)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u]:
                continue
            pu = pot[u]
            for ei, e in enumerate(adj[u]):
                v, cap, cost, _rev = e
                if cap <= 0:
                    continue
                nd = d + cost + pu - pot[v]
                if nd < dist[v]:
                    dist[v] = nd
                    prev_v[v] = u
                    prev_e[v] = ei
                    heapq.heappush(pq, (nd, v))
        if dist[sink] == inf:
            break
        for i in range(n):
            if dist[i] < inf:
                pot[i] += dist[i]
        push = inf
        v = sink
        while v != src:
            u = prev_v[v]
            cap = adj[u][prev_e[v]][1]
            if cap < push:
                push = cap
            v = u
        v = sink
        while v != src:
            u = prev_v[v]
            e = adj[u][prev_e[v]]
            e[1] -= push
            adj[v][e[3]][1] += push
            v = u


def _solve_flow_once(ctx: MatchContext, pairs: list[Pair]) -> list[Pair]:
    if not pairs:
        return []
    cap = int(ctx.settings["max_monthly_allocations"])
    best: dict[tuple[int, int], Pair] = {}   # (resource, person) 당 최고 점수 요청 1개만
    for p in pairs:
        k = (p.resource_id, p.person_id)
        if k not in best or p.score > best[k].score:
            best[k] = p

    node_id: dict[tuple, int] = {("S",): 0, ("T",): 1}
    adj: list[list[list[int]]] = [[], []]

    def nid(key: tuple) -> int:
        idx = node_id.get(key)
        if idx is None:
            idx = len(adj)
            node_id[key] = idx
            adj.append([])
        return idx

    def add_edge(u: int, v: int, capacity: int, cost: int) -> list[int]:
        fwd = [v, capacity, cost, len(adj[v])]
        rev = [u, 0, -cost, len(adj[u])]
        adj[u].append(fwd)
        adj[v].append(rev)
        return fwd

    src, sink = 0, 1
    for rid in {p.resource_id for p in best.values()}:
        stock = ctx.stock_left(rid)
        if stock > 0:
            add_edge(src, nid(("R", rid)), stock, 0)

    # 모든 경로가 정확히 R→PT 엣지를 1번 지나므로 (최대 점수 - 점수) >= 0 으로 비용을 이동
    shift = max((int(round(p.score * 100)) for p in best.values()), default=0)
    pt_seen: set[tuple[int, str]] = set()
    persons: set[int] = set()
    pair_edges: list[tuple[list[int], Pair]] = []

    for (rid, pid), p in best.items():
        r_node = nid(("R", rid))
        pt_key = ("PT", pid, p.type)
        pt_node = nid(pt_key)
        cost = shift - int(round(p.score * 100))
        pair_edges.append((add_edge(r_node, pt_node, 1, cost), p))
        if (pid, p.type) not in pt_seen:
            pt_seen.add((pid, p.type))
            add_edge(pt_node, nid(("P", pid)), 1, 0)
        persons.add(pid)

    for pid in persons:
        left = max(0, cap - ctx.person_month_count(pid))
        if left > 0:
            add_edge(nid(("P", pid)), sink, left, 0)

    _min_cost_max_flow(len(adj), src, sink, adj)
    return [p for edge, p in pair_edges if edge[1] == 0]


def solve_flow(ctx: MatchContext, pairs: list[Pair]) -> list[Pair]:
    """복합 욕구 요청(request_id 1건이 여러 유형에 매칭)이 한 배치에 2회 이상 배정되면
    가장 높은 점수의 유형만 유지하고 나머지 (request_id, type) 을 제외해 재최적화한다(재고 유실 방지)."""
    cur = list(pairs)
    for _ in range(16):
        chosen = _solve_flow_once(ctx, cur)
        by_req: dict[int, list[Pair]] = {}
        for p in chosen:
            if p.request_id is not None:
                by_req.setdefault(p.request_id, []).append(p)
        dups = {rq: ps for rq, ps in by_req.items() if len(ps) > 1}
        if not dups:
            return chosen
        drop: set[tuple[int, str]] = set()
        for rq, ps in dups.items():
            ps.sort(key=lambda x: (-x.score, x.resource_id))
            for loser in ps[1:]:
                drop.add((rq, loser.type))
        next_cur = [p for p in cur if (p.request_id, p.type) not in drop]
        if len(next_cur) == len(cur):
            return chosen
        cur = next_cur
    return _solve_flow_once(ctx, cur)


def solve(ctx: MatchContext, pairs: list[Pair], strategy: float, solver: str = "flow") -> tuple[list[Pair], str]:
    if solver == "flow":
        try:
            return solve_flow(ctx, pairs), "flow"
        except Exception:  # noqa: BLE001 - 어떤 이유로든 실패하면 탐욕 폴백
            pass
    return solve_greedy(ctx, pairs, fair_decay=1.0 - 0.3 * strategy), "greedy"


def autopilot_plan(ctx: MatchContext, strategy: float | None = None, resource_ids: list[int] | None = None,
                   types: list[str] | None = None, solver: str = "flow", include_general: bool = False) -> dict:
    t0 = time.perf_counter()
    st = ctx.settings["strategy"] if strategy is None else strategy
    weights = effective_weights(ctx.settings, st)
    r_set = set(resource_ids) if resource_ids else None
    t_set = set(types) if types else None
    min_score = float(ctx.settings["min_auto_score"])

    pairs_req = build_pairs(ctx, weights, r_set, t_set, min_score)
    chosen_req, used = solve(ctx, pairs_req, st, solver)

    pairs_gen: list[Pair] = []
    chosen_gen: list[Pair] = []
    if include_general:
        snap = (
            dict(ctx.month_count),
            dict(ctx.draft_by_person_type),
            dict(ctx.draft_by_request),
            dict(ctx.draft_qty_by_resource),
        )
        try:
            for p in chosen_req:
                ctx.add_draft(p.person_id, p.type, p.request_id, p.resource_id, 1)
            pairs_gen = build_general_pairs(ctx, weights, r_set, t_set, min_score)
            chosen_gen, used_gen = solve(ctx, pairs_gen, st, solver)
            if used_gen != "flow":
                used = used_gen
        finally:
            ctx.month_count, ctx.draft_by_person_type, ctx.draft_by_request, ctx.draft_qty_by_resource = snap

    all_pairs = pairs_req + pairs_gen
    chosen = chosen_req + chosen_gen
    prio = _resource_priority(ctx, all_pairs)
    chosen.sort(key=lambda p: (prio.get(p.resource_id, (9, 0, 0)), p.request_id is None, -p.score, p.request_id or 0, p.person_id))
    return {"pairs": chosen, "candidate_pairs": len(all_pairs), "solver": used, "strategy": st,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
