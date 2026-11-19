import time
from datetime import date, timedelta

import pytest

from app.db.models import Allocation, Request, Resource
from app.matching import eligibility as el
from app.matching.context import MatchContext, add_months, months_between
from app.matching.engine import candidates_for_request, candidates_for_resource
from app.matching.scoring import FACTORS, effective_weights
from app.services.settings import get_settings, update_settings
from tests import factories as f
from tests.conftest import TODAY


def codes(vs):
    return {v.code for v in vs}


def ctx_of(s, **kw):
    return MatchContext.build(s, today=TODAY, **kw)


# ---------- 쿨다운 ----------
def test_months_between_and_add_months():
    assert months_between(date(2026, 8, 19), date(2026, 11, 19)) == 3
    assert months_between(date(2026, 8, 20), date(2026, 11, 19)) == 2
    assert add_months(date(2026, 8, 31), 3) == date(2026, 11, 30)


def test_cooldown_boundary_exact_months(session):
    ok = f.person(session, "경계통과")
    blocked = f.person(session, "경계차단")
    f.done_alloc(session, ok, "MF", date(2026, 8, 19))       # 정확히 3개월 → 허용
    f.done_alloc(session, blocked, "MF", date(2026, 8, 20))  # 2개월+30일 → 쿨다운
    r1, r2 = f.request(session, ok), f.request(session, blocked)
    res = f.resource(session)
    ctx = ctx_of(session)
    assert "COOLDOWN" not in codes(el.check(ctx, r1, res))
    v = el.check(ctx, r2, res)
    assert "COOLDOWN" in codes(v)
    assert "쿨다운" in next(x for x in v if x.code == "COOLDOWN").message


def test_cooldown_is_per_type(session):
    p = f.person(session)
    f.done_alloc(session, p, "HS", date(2026, 10, 1))
    r = f.request(session, p, "MF")
    res = f.resource(session, "MF")
    assert "COOLDOWN" not in codes(el.check(ctx_of(session), r, res))


def test_cooldown_per_type_setting(session):
    p = f.person(session)
    f.done_alloc(session, p, "MF", date(2026, 10, 19))   # 1개월 전
    r, res = f.request(session, p), f.resource(session)
    assert "COOLDOWN" in codes(el.check(ctx_of(session), r, res))
    update_settings(session, {"cooldown_by_type": {"MF": 1}})
    assert "COOLDOWN" not in codes(el.check(ctx_of(session), r, res))


def test_same_name_different_person_not_contaminated(session):
    a = f.person(session, "김철수", "가동")
    b = f.person(session, "김철수", "나동")
    f.done_alloc(session, a, "MF", date(2026, 11, 1))
    ra, rb = f.request(session, a), f.request(session, b)
    res = f.resource(session)
    ctx = ctx_of(session)
    assert "COOLDOWN" in codes(el.check(ctx, ra, res))
    assert "COOLDOWN" not in codes(el.check(ctx, rb, res))   # 이름 기준이었다면 오판정


# ---------- 월 최대 / 재고 / 유통기한 ----------
def test_month_limit_counts_confirmed_and_drafts(session):
    p = f.person(session)
    f.done_alloc(session, p, "HS", date(2026, 11, 2))
    from app.services.allocation import create_draft
    r1 = f.request(session, p, "MF")
    res = f.resource(session, qty=5)
    create_draft(session, r1.id, res.id, month="2026-11")
    r2 = f.request(session, p, "ES")
    res2 = f.resource(session, "ES", "ES_ETC")
    ctx = ctx_of(session, month="2026-11")
    assert "MONTH_LIMIT" in codes(el.check(ctx, r2, res2))   # 확정1 + 초안1 = 2


def test_month_limit_other_month_not_counted(session):
    p = f.person(session)
    f.done_alloc(session, p, "HS", date(2026, 10, 2))
    f.done_alloc(session, p, "OS", date(2026, 10, 3))
    r = f.request(session, p)
    res = f.resource(session)
    assert "MONTH_LIMIT" not in codes(el.check(ctx_of(session, month="2026-11"), r, res))


def test_stock_reflects_drafts_not_overridable(session):
    from app.services.allocation import AllocationError, create_draft
    p1, p2 = f.person(session, "가"), f.person(session, "나")
    r1, r2 = f.request(session, p1), f.request(session, p2)
    res = f.resource(session, qty=1)
    create_draft(session, r1.id, res.id)
    v = el.check(ctx_of(session), r2, res)
    nostock = next(x for x in v if x.code == "NO_STOCK")
    assert nostock.overridable is False
    with pytest.raises(AllocationError):
        create_draft(session, r2.id, res.id, rule_override_note="예외")


def test_expired_blocked_and_soon_flag(session):
    p = f.person(session)
    r = f.request(session, p)
    expired = f.resource(session, expires=TODAY - timedelta(days=1))
    soon = f.resource(session, expires=TODAY + timedelta(days=5))
    ctx = ctx_of(session)
    assert "EXPIRED" in codes(el.check(ctx, r, expired))
    assert not el.check(ctx, r, soon)
    assert el.is_expiring_soon(ctx, soon) and not el.is_expiring_soon(ctx, expired)


def test_type_mismatch_is_overridable_violation(session):
    p = f.person(session)
    r = f.request(session, p, "HS")
    res = f.resource(session, "MF")
    v = el.check(ctx_of(session), r, res)
    assert codes(v) == {"TYPE_MISMATCH"} and v[0].overridable


# ---------- 점수 ----------
def test_score_bounds_and_breakdown(session, imported):
    ctx = ctx_of(session)
    res = next(iter(ctx.resources.values()))
    cands = candidates_for_resource(ctx, res.id)
    assert cands
    for c in cands:
        assert 0 <= c["score"] <= 100
        assert set(c["factors"]) == set(FACTORS)
        assert all(0 <= v <= 1 for v in c["factors"].values())
        assert abs(sum(c["contrib"].values()) - c["score"]) < 0.1
        assert len(c["chips"]) == 3


def test_scores_discriminate_unlike_legacy(session, imported):
    """legacy 는 거리·최근미수혜·공정성이 상수라 동점 다수. 새 엔진은 변별해야 한다."""
    ctx = ctx_of(session)
    for res in list(ctx.resources.values())[:5]:
        elig = [c for c in candidates_for_resource(ctx, res.id) if c["eligible"]]
        if len(elig) >= 5:
            assert len({c["score"] for c in elig}) >= len(elig) * 0.6


def test_fairness_prefers_those_with_less_history(session):
    rich, poor = f.person(session, "수혜많음"), f.person(session, "수혜없음")
    for m in (1, 2, 3):
        f.done_alloc(session, rich, "ES", date(2026, m, 5), amount=100000)
    r1, r2 = f.request(session, rich, "MF"), f.request(session, poor, "MF")
    res = f.resource(session)
    ctx = ctx_of(session)
    by = {c["person_id"]: c for c in candidates_for_resource(ctx, res.id)}
    assert by[poor.id]["factors"]["fairness"] > by[rich.id]["factors"]["fairness"]


def test_urgency_grows_with_waiting_days(session):
    old, new = f.person(session, "오래"), f.person(session, "최근")
    f.request(session, old, requested=TODAY - timedelta(days=50))
    f.request(session, new, requested=TODAY - timedelta(days=2))
    res = f.resource(session)
    ctx = ctx_of(session)
    by = {c["person_id"]: c for c in candidates_for_resource(ctx, res.id)}
    assert by[old.id]["factors"]["urgency"] > by[new.id]["factors"]["urgency"]


def test_protection_class_ordering(session):
    a, b, c = (f.person(session, n, prot=p) for n, p in (("기", "기초수급"), ("차", "차상위"), ("일", "일반")))
    for p in (a, b, c):
        f.request(session, p)
    res = f.resource(session)
    by = {x["person_id"]: x["factors"]["vulnerability"] for x in candidates_for_resource(ctx_of(session), res.id)}
    assert by[a.id] > by[b.id] > by[c.id]


def test_category_match_beats_type_only(session):
    p1, p2 = f.person(session, "쌀필요"), f.person(session, "유형만")
    f.request(session, p1, category="MF_RICE")
    f.request(session, p2)
    res = f.resource(session, category="MF_RICE")
    by = {x["person_id"]: x for x in candidates_for_resource(ctx_of(session), res.id)}
    assert by[p1.id]["factors"]["need"] == 1.0 and by[p1.id]["category_match"]
    assert by[p2.id]["factors"]["need"] == 0.6


def test_proximity_same_adjacent_other(session):
    d = f.donor(session, district="가동")
    near, adj, far = (f.person(session, n, district=x) for n, x in (("동일", "가동"), ("인접", "나동"), ("먼", "다동")))
    for p in (near, adj, far):
        f.request(session, p)
    update_settings(session, {"district_adjacency": [["가동", "나동"]]})
    res = f.resource(session, donor_=d)
    by = {x["person_id"]: x["factors"]["proximity"] for x in candidates_for_resource(ctx_of(session), res.id)}
    assert (by[near.id], by[adj.id], by[far.id]) == (1.0, 0.6, 0.3)


def test_strategy_shifts_weights(session):
    st = get_settings(session)
    urgent, fair = effective_weights(st, 0.0), effective_weights(st, 1.0)
    assert urgent["urgency"] > st["weights"]["urgency"] > fair["urgency"]
    assert fair["fairness"] > st["weights"]["fairness"] > urgent["fairness"]
    assert abs(sum(urgent.values()) - 1) < 1e-9 and abs(sum(fair.values()) - 1) < 1e-9


def test_embedding_similarity_raises_need(session):
    import numpy as np
    from app.ai.vectors import to_blob
    p1, p2 = f.person(session, "유사"), f.person(session, "무관")
    r1 = f.request(session, p1, embedding=to_blob(np.array([1.0, 0.0, 0.0])))
    r2 = f.request(session, p2, embedding=to_blob(np.array([0.0, 1.0, 0.0])))
    res = f.resource(session, embedding=to_blob(np.array([1.0, 0.0, 0.0])))
    by = {x["person_id"]: x["factors"]["need"] for x in candidates_for_resource(ctx_of(session), res.id)}
    assert by[p1.id] > by[p2.id] == pytest.approx(0.6)


# ---------- 성능 ----------
def test_candidate_latency_under_100ms(session, imported):
    ctx = ctx_of(session)
    res_id = next(iter(ctx.resources))
    req_id = next(iter(ctx.requests))
    t = time.perf_counter()
    for _ in range(5):
        candidates_for_resource(ctx, res_id)
        candidates_for_request(ctx, req_id)
    avg_ms = (time.perf_counter() - t) / 10 * 1000
    assert avg_ms < 100, f"{avg_ms:.1f}ms"
    t = time.perf_counter()
    MatchContext.build(session, today=TODAY)
    assert (time.perf_counter() - t) * 1000 < 500
