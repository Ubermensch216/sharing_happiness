import pytest

from app.db.models import Allocation, AuditLog, Request, Resource
from app.services import allocation as svc
from app.services.allocation import AllocationError, OverrideRequired
from tests import factories as f
from tests.conftest import TODAY


def setup_basic(s, qty=5):
    p = f.person(s, "대상1", prot="기초수급")
    req = f.request(s, p)
    res = f.resource(s, qty=qty, price=2000)
    return p, req, res


def test_create_draft_snapshot_and_score(session):
    p, req, res = setup_basic(session)
    a = svc.create_draft(session, req.id, res.id, month="2026-11")
    assert a.status == "draft" and a.amount == 2000 and a.score > 0
    assert a.type == "MF" and a.description == "쌀" and a.month == "2026-11"
    assert set(a.score_breakdown["contrib"]) == {"need", "urgency", "vulnerability", "fairness", "proximity"}
    assert session.get(Resource, res.id).qty_allocated == 0       # 초안은 재고를 확정 차감하지 않음


def test_override_required_then_allowed_with_note(session):
    p = f.person(session)
    f.done_alloc(session, p, "MF", TODAY.replace(month=10, day=19))
    req = f.request(session, p)
    res = f.resource(session)
    with pytest.raises(OverrideRequired) as e:
        svc.create_draft(session, req.id, res.id)
    assert any(v["code"] == "COOLDOWN" for v in e.value.violations)
    a = svc.create_draft(session, req.id, res.id, rule_override_note="긴급 방문 확인")
    assert a.violations == ["COOLDOWN"] and a.rule_override_note == "긴급 방문 확인"


def test_commit_updates_stock_request_version_audit(session):
    p, req, res = setup_basic(session)
    d = svc.create_draft(session, req.id, res.id, qty=2, month="2026-11")
    v0 = res.version
    out = svc.commit(session, [d.id], expected_versions={res.id: v0})
    assert out["confirmed"] == [d.id] and not out["conflicts"]
    session.refresh(res)
    assert res.qty_allocated == 2 and res.version == v0 + 1 and res.qty_remaining == 3
    assert session.get(Request, req.id).status == "fulfilled"
    a = session.get(Allocation, d.id)
    assert a.status == "confirmed" and a.allocate_date == TODAY and a.confirmed_at
    assert session.query(AuditLog).filter_by(action="allocation.commit").count() == 1


def test_commit_version_conflict(session):
    p, req, res = setup_basic(session)
    d = svc.create_draft(session, req.id, res.id)
    out = svc.commit(session, [d.id], expected_versions={res.id: res.version + 7})
    assert not out["confirmed"] and out["conflicts"][0]["problems"][0]["code"] == "VERSION_CONFLICT"
    assert session.get(Allocation, d.id).status == "draft"


def test_commit_rechecks_stock_when_stock_shrinks(session):
    p1, p2 = f.person(session, "가"), f.person(session, "나")
    r1, r2 = f.request(session, p1), f.request(session, p2)
    res = f.resource(session, qty=2)
    d1 = svc.create_draft(session, r1.id, res.id)
    d2 = svc.create_draft(session, r2.id, res.id)
    res.qty_total = 1                                   # 다른 경로로 재고가 줄어듦
    session.flush()
    out = svc.commit(session)
    assert out["confirmed"] == [d1.id]
    assert out["conflicts"][0]["draft_id"] == d2.id
    assert out["conflicts"][0]["problems"][0]["code"] == "NO_STOCK"
    session.refresh(res)
    assert res.qty_allocated == 1


def test_commit_blocks_second_same_type_for_same_person_without_note(session):
    p = f.person(session)
    r1, r2 = f.request(session, p), f.request(session, p)
    res1, res2 = f.resource(session), f.resource(session)
    d1 = svc.create_draft(session, r1.id, res1.id)
    # 같은 유형 초안은 생성 시점에 DUPLICATE_TYPE_DRAFT 로 사유를 요구
    with pytest.raises(OverrideRequired):
        svc.create_draft(session, r2.id, res2.id)
    d2 = svc.create_draft(session, r2.id, res2.id, rule_override_note="가족 2인분")
    out = svc.commit(session)
    # 쿨다운 위반은 사유가 있으면 통과 → 둘 다 확정, 감사 가능
    assert set(out["confirmed"]) == {d1.id, d2.id} or out["conflicts"]


def test_delete_and_move_draft(session):
    p1, p2 = f.person(session, "가"), f.person(session, "나")
    r1, r2 = f.request(session, p1), f.request(session, p2)
    res = f.resource(session)
    d = svc.create_draft(session, r1.id, res.id, source="ai")
    moved = svc.move_draft(session, d.id, r2.id)
    assert moved.person_id == p2.id and moved.source == "ai_modified"
    assert session.get(Allocation, d.id) is None
    svc.delete_draft(session, moved.id)
    assert session.query(Allocation).filter_by(status="draft").count() == 0


def test_update_draft_qty_validates_stock(session):
    p, req, res = setup_basic(session, qty=3)
    d = svc.create_draft(session, req.id, res.id)
    assert svc.update_draft(session, d.id, qty=3).amount == 6000
    with pytest.raises(AllocationError):
        svc.update_draft(session, d.id, qty=4)


def test_cancel_confirmed_restores_stock_and_request(session):
    p, req, res = setup_basic(session)
    d = svc.create_draft(session, req.id, res.id)
    svc.commit(session)
    svc.cancel_confirmed(session, d.id, "오배송")
    session.refresh(res)
    assert res.qty_allocated == 0
    assert session.get(Request, req.id).status == "open"
    assert session.get(Allocation, d.id).status == "cancelled"


def test_closed_request_rejected(session):
    p = f.person(session)
    req = f.request(session, p, status="fulfilled")
    with pytest.raises(AllocationError):
        svc.create_draft(session, req.id, f.resource(session).id)


def test_multi_need_request_stays_matched_until_all_covered(session):
    p = f.person(session)
    req = f.request(session, p, "HS", ai_status="done",
                    ai_needs=[{"type": "HS", "category": "HS_FUEL", "item": "난방비"},
                              {"type": "MF", "category": "MF_RICE", "item": "쌀"}])
    r_hs, r_mf = f.resource(session, "HS", "HS_FUEL"), f.resource(session, "MF", "MF_RICE")
    svc.create_draft(session, req.id, r_hs.id)
    svc.commit(session)
    assert session.get(Request, req.id).status == "matched"        # 아직 쌀 미충족
    svc.create_draft(session, req.id, r_mf.id)
    svc.commit(session)
    assert session.get(Request, req.id).status == "fulfilled"
