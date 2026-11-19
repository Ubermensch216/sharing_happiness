import random
import time
from collections import Counter
from datetime import date, timedelta

import pytest

from app.db.models import Allocation, Request, Resource
from app.matching.context import MatchContext
from app.matching.optimizer import autopilot_plan, build_pairs
from app.matching.scoring import effective_weights
from app.services import allocation as svc
from app.services import autopilot
from tests import factories as f
from tests.conftest import TODAY


def assert_no_violations(session, month="2026-11", cap=2):
    """초안+확정 전체에 대해 모든 하드 제약이 지켜졌는지 독립적으로 검사."""
    drafts = list(session.query(Allocation).filter(Allocation.status == "draft"))
    per_person = Counter(a.person_id for a in drafts)
    per_pt = Counter((a.person_id, a.type) for a in drafts)
    per_res = Counter()
    for a in drafts:
        per_res[a.resource_id] += a.qty
    done_month = Counter(a.person_id for a in session.query(Allocation).filter(
        Allocation.status.in_(("confirmed", "delivered")), Allocation.month == month))
    for pid, n in per_person.items():
        assert n + done_month.get(pid, 0) <= cap, f"월 최대 위반 person={pid}"
    assert all(v == 1 for v in per_pt.values()), "동일 유형 중복"
    for rid, used in per_res.items():
        r = session.get(Resource, rid)
        assert used <= r.qty_remaining, f"재고 초과 resource={rid}"
        assert r.expires_at is None or r.expires_at >= TODAY
    # 쿨다운: 같은 유형 확정 이력이 최근 3개월 이내인 사람에게 초안이 없어야 함
    for a in drafts:
        for h in session.query(Allocation).filter(Allocation.person_id == a.person_id, Allocation.type == a.type,
                                                  Allocation.status.in_(("confirmed", "delivered"))):
            from app.matching.context import months_between
            assert months_between(h.allocate_date, TODAY) >= 3, f"쿨다운 위반 person={a.person_id}"
        req = session.get(Request, a.request_id)
        assert req.status in ("open", "matched")


@pytest.mark.parametrize("solver", ["flow", "greedy"])
def test_autopilot_on_real_data_no_violations_and_fast(session, imported, solver):
    t = time.perf_counter()
    out = autopilot.run(session, solver=solver)
    elapsed = time.perf_counter() - t
    assert elapsed < 2.0, f"{solver} {elapsed:.2f}s"
    assert out["stats"]["assigned"] > 0
    assert out["stats"]["solver"] == solver
    assert not out["skipped"]
    assert_no_violations(session)
    for a in session.query(Allocation).filter_by(status="draft"):
        assert a.source == "ai" and a.reason_text and a.score >= 30 and a.batch_id == out["batch_id"]


def test_flow_not_worse_than_greedy(session, imported):
    ctx = MatchContext.build(session, today=TODAY)
    w = effective_weights(ctx.settings, 0.5)
    pairs = build_pairs(ctx, w, None, None, 30)
    flow = autopilot_plan(ctx, 0.5, solver="flow")
    greedy = autopilot_plan(ctx, 0.5, solver="greedy")
    f_key = (len(flow["pairs"]), sum(p.score for p in flow["pairs"]))
    g_key = (len(greedy["pairs"]), sum(p.score for p in greedy["pairs"]))
    assert f_key[0] >= g_key[0]
    if f_key[0] == g_key[0]:
        assert f_key[1] >= g_key[1] - 1e-6
    assert pairs


def test_rerun_replaces_ai_drafts_but_keeps_manual(session, imported):
    ctx = MatchContext.build(session, today=TODAY)
    req = next(iter(ctx.requests.values()))
    res = next(r for r in ctx.resources.values() if r.type == req.type and ctx.stock_left(r.id) > 0)
    manual = svc.create_draft(session, req.id, res.id, source="manual")
    first = autopilot.run(session)
    second = autopilot.run(session)
    ai = session.query(Allocation).filter_by(status="draft", source="ai").count()
    assert ai == second["stats"]["assigned"]
    assert session.get(Allocation, manual.id) is not None
    assert_no_violations(session)


def test_confirmed_history_respected_after_commit(session, imported):
    autopilot.run(session)
    out = svc.commit(session)
    assert out["confirmed"] and not out["conflicts"]
    # 확정 뒤 다시 돌리면 방금 받은 사람은 쿨다운·월최대로 제외되어야 한다
    again = autopilot.run(session)
    assert_no_violations(session)
    got_before = {a.person_id for a in session.query(Allocation).filter(Allocation.id.in_(out["confirmed"]))}
    new_types = {(a.person_id, a.type) for a in session.query(Allocation).filter_by(status="draft")}
    done_types = {(a.person_id, a.type) for a in session.query(Allocation).filter(Allocation.id.in_(out["confirmed"]))}
    assert not (new_types & done_types)
    assert got_before


def test_strategy_changes_who_gets_resources(session, imported):
    # 같은 데이터에서 긴급 우선 vs 공평 분배는 서로 다른 평균 요소를 낳아야 한다
    def run(strategy):
        for a in session.query(Allocation).filter_by(status="draft").all():
            session.delete(a)
        session.flush()
        out = autopilot.run(session, strategy=strategy)
        rows = session.query(Allocation).filter_by(status="draft").all()
        n = max(1, len(rows))
        return (sum(a.score_breakdown["factors"]["urgency"] for a in rows) / n,
                sum(a.score_breakdown["factors"]["fairness"] for a in rows) / n, out["stats"]["assigned"])
    urg0, fair0, n0 = run(0.0)
    urg1, fair1, n1 = run(1.0)
    assert n0 > 0 and n1 > 0
    assert urg0 >= urg1 - 1e-9
    assert fair1 >= fair0 - 1e-9


def test_random_instances_never_violate_constraints(session):
    """속성 기반 반복: 무작위 데이터에서도 제약 위반 0건."""
    rng = random.Random(7)
    for trial in range(8):
        for a in session.query(Allocation).all():
            session.delete(a)
        session.query(Request).delete()
        session.query(Resource).delete()
        from app.db.models import Person
        session.query(Person).delete()
        session.flush()
        people = [f.person(session, f"P{trial}-{i}", district=rng.choice("가나다"), prot=rng.choice(["기초수급", "차상위", "일반"]))
                  for i in range(rng.randint(10, 40))]
        for p in people:
            for _ in range(rng.randint(1, 2)):
                f.request(session, p, rng.choice(["MF", "HS", "ES"]), requested=TODAY - timedelta(days=rng.randint(0, 90)))
            if rng.random() < 0.3:
                f.done_alloc(session, p, rng.choice(["MF", "HS", "ES"]), TODAY - timedelta(days=rng.randint(0, 200)))
        for _ in range(rng.randint(3, 12)):
            t = rng.choice(["MF", "HS", "ES"])
            f.resource(session, t, f"{t}_ETC", qty=rng.randint(1, 8),
                       expires=rng.choice([None, TODAY + timedelta(days=rng.randint(-5, 30))]))
        for solver in ("flow", "greedy"):
            out = autopilot.run(session, solver=solver, strategy=rng.random())
            assert not out["skipped"]
            assert_no_violations(session)


def test_scale_40x120_under_two_seconds(session):
    rng = random.Random(1)
    ppl = [f.person(session, f"N{i}", district=rng.choice("가나다라"), prot=rng.choice(["기초수급", "차상위", "일반"])) for i in range(120)]
    for p in ppl:
        f.request(session, p, rng.choice(["MF", "HS", "CS", "ES", "MD", "OS"]), requested=TODAY - timedelta(days=rng.randint(0, 90)))
    for i in range(40):
        t = rng.choice(["MF", "HS", "CS", "ES", "MD", "OS"])
        f.resource(session, t, f"{t}_ETC", qty=rng.randint(3, 15))
    t = time.perf_counter()
    out = autopilot.run(session)
    assert time.perf_counter() - t < 2.0
    assert out["stats"]["assigned"] > 0
    assert_no_violations(session)


def test_batch_acceptance_kpi(session, imported):
    out = autopilot.run(session)
    ids = out["draft_ids"]
    assert len(ids) >= 3
    svc.delete_draft(session, ids[0])                                   # 거절
    ctx = MatchContext.build(session, today=TODAY)
    svc.update_draft(session, ids[1], qty=1)                            # 수정
    kpi = autopilot.batch_acceptance(session, out["batch_id"])
    assert kpi["rejected"] == 1 and kpi["modified"] == 1
    assert kpi["kept"] == kpi["assigned"] - 2
    assert 0 < kpi["acceptance_rate"] < 1
