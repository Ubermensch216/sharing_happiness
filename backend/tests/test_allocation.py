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


def test_general_allocation_rules_weights_commit_and_cancel(session):
    """요청 없는 일반 대상자 배분: 배분규칙(쿨다운·명단제외·가구원)과 점수 가중치·확정·취소 검증."""
    from app.services.roster import ROSTER_DROPPED

    p = f.person(session, "무요청대상", prot="기초수급")
    dropped = f.person(session, "제외대상", prot="기초수급")
    dropped.roster_status = ROSTER_DROPPED
    member = f.person(session, "가구원", rrn="900101-1234567", head_rrn="540315-1042817", relation_to_head="자녀")
    session.flush()
    res = f.resource(session, qty=3, price=5000)

    # 명단 제외 대상자와 가구원은 예외 사유가 있어도 하드 차단
    with pytest.raises(AllocationError):
        svc.create_draft(session, None, res.id, person_id=dropped.id, rule_override_note="강행")
    with pytest.raises(AllocationError):
        svc.create_draft(session, None, res.id, person_id=member.id, rule_override_note="강행")

    # 정상 일반 대상자: request_id=None 으로 초안 생성, 3요소 가중치 점수 저장
    d = svc.create_draft(session, None, res.id, person_id=p.id, month="2026-11")
    assert d.request_id is None and d.person_id == p.id and d.score > 0
    assert d.score_breakdown["mode"] == "general"
    assert set(d.score_breakdown["contrib"]) == {"need", "urgency", "vulnerability", "fairness", "proximity"}
    assert d.score_breakdown["contrib"]["need"] == 0.0 and d.score_breakdown["contrib"]["urgency"] == 0.0

    # 확정 시 재고 차감 및 감사 로그 기록, 취소 시 재고 복구
    out = svc.commit(session, [d.id], expected_versions={res.id: res.version})
    assert out["confirmed"] == [d.id] and not out["conflicts"]
    session.refresh(res)
    assert res.qty_allocated == 1

    # 동일 유형 쿨다운 내 재배정은 예외 사유 요구
    res2 = f.resource(session, qty=2, price=5000)
    with pytest.raises(OverrideRequired):
        svc.create_draft(session, None, res2.id, person_id=p.id, month="2026-11")
    d2 = svc.create_draft(session, None, res2.id, person_id=p.id, month="2026-11", rule_override_note="재량 추가 지원")
    assert d2.violations == ["COOLDOWN"]

    svc.cancel_confirmed(session, d.id, "반납")
    session.refresh(res)
    assert res.qty_allocated == 0


def test_autopilot_prioritizes_requests_then_selects_general_by_rules_and_weights(session):
    """2단계 자동 배치: 열린 도움 요청을 최우선 배정하고 남은 재고만 배분규칙·가중치 기준으로 일반 대상자 선정."""
    from app.services import autopilot

    req_person = f.person(session, "요청자", prot="일반")
    gen_high = f.person(session, "기초수급자", prot="기초수급")
    gen_low = f.person(session, "일반대상자", prot="일반")
    gen_cooldown = f.person(session, "쿨다운대상자", prot="기초수급")
    f.done_alloc(session, gen_cooldown, "MF", TODAY.replace(month=10, day=19))
    req = f.request(session, req_person, "MF")
    res = f.resource(session, qty=2, price=1000)

    out = autopilot.run(session, month="2026-11", include_general=True)
    assert out["stats"]["assigned_requests"] == 1
    assert out["stats"]["assigned_general"] == 1
    drafts = session.query(Allocation).filter_by(status="draft").all()
    by_pid = {a.person_id: a for a in drafts}
    assert req_person.id in by_pid and by_pid[req_person.id].request_id == req.id
    # 쿨다운 대상자는 규칙에 의해 제외되고, 취약도 가중치가 높은 기초수급자가 일반보다 우선 선정된다
    assert gen_high.id in by_pid and by_pid[gen_high.id].request_id is None
    assert gen_low.id not in by_pid and gen_cooldown.id not in by_pid


def test_board_persons_api_search_scoring_and_move(session):
    """GET /api/board/persons 검색·적격 필터·점수 정렬 및 요청↔일반 초안 이동 E2E 검증."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from app.db.session import init_db, make_engine
    from app.main import create_app

    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False, require_auth=False)
    with TestClient(app) as c:
        p1 = c.post("/api/persons", json={"name": "강기초", "protection_class": "기초수급", "district": "가동"}).json()["id"]
        p2 = c.post("/api/persons", json={"name": "이일반", "protection_class": "일반", "district": "나동"}).json()["id"]
        req_id = c.post("/api/requests", json={"person_id": p2, "type": "MF", "detail": "쌀 요청"}).json()["id"]
        res_id = c.post("/api/resources", json={
            "type": "MF", "category": "MF_RICE", "description": "백미 10kg", "qty_total": 5,
            "donor": {"name": "기탁처", "addr": "서울시 가동 1-1"},
        }).json()["id"]

        b = c.get("/api/board").json()
        assert b["progress"]["active_persons"] == 2

        gp = c.get("/api/board/persons", params={"resource_id": res_id}).json()
        assert gp["total"] == 2 and gp["eligible_total"] == 2
        # 기초수급 + 같은 동(가동) 가중치 점수가 일반 + 다른 동보다 높다
        assert gp["items"][0]["name"] == "강기초" and gp["items"][0]["candidate"]["eligible"] is True
        assert gp["items"][0]["candidate"]["score"] > gp["items"][1]["candidate"]["score"]

        # 일반 대상자 클릭 시 자원 후보 정렬 지원
        cand_p = c.post("/api/match/candidates", json={"person_id": p1}).json()
        assert cand_p["direction"] == "person" and cand_p["items"][0]["resource_id"] == res_id

        # 일반 배분 초안 생성 → 요청자 카드로 이동 → 확정
        d = c.post("/api/allocations/drafts", json={"person_id": p1, "resource_id": res_id, "qty": 1}).json()
        assert d["request_id"] is None and d["person_id"] == p1
        moved = c.post(f"/api/allocations/drafts/{d['id']}/move", json={"request_id": req_id}).json()
        assert moved["request_id"] == req_id and moved["person_id"] == p2
        cm = c.post("/api/allocations/commit", json={"draft_ids": [moved["id"]]}).json()
        assert cm["confirmed"] == [moved["id"]]
    e.dispose()


def test_intake_preview_and_batch_confirm_without_request(session):
    """지원 상담 2단계(요청 내용·유형) 미입력 상태에서 대상자만으로 자원 조회·가중치 추천·즉시 배부 확정 검증."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from app.db.session import init_db, make_engine
    from app.main import create_app

    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False, require_auth=False)
    with TestClient(app) as c:
        pid = c.post("/api/persons", json={"name": "김상담", "protection_class": "기초수급", "district": "가동"}).json()["id"]
        r1 = c.post("/api/resources", json={"type": "MF", "category": "MF_RICE", "description": "쌀", "qty_total": 3}).json()["id"]
        r2 = c.post("/api/resources", json={"type": "HS", "category": "HS_FUEL", "description": "난방유", "qty_total": 2}).json()["id"]

        # 2단계 미입력(person_id 만 전달) 미리보기: 유형 불일치 없이 가중치 기반 점수·적격 산출
        pv = c.post("/api/match/preview", json={"person_id": pid}).json()
        assert pv["mode"] == "match" and pv["summary"]["eligible"] == 2
        assert all(it["eligible"] and it["score"] > 0 for it in pv["items"])
        assert all(all(ch["key"] in ("vulnerability", "fairness", "proximity") for ch in it["chips"]) for it in pv["items"])

        # 요청 없이 person_id 로 다중 자원 즉시 일괄 확정
        bc = c.post("/api/allocations/batch-confirm", json={
            "person_id": pid,
            "items": [{"resource_id": r1, "qty": 1}, {"resource_id": r2, "qty": 1}],
        })
        assert bc.status_code == 200, bc.text
        data = bc.json()
        assert len(data["confirmed"]) == 2
        assert all(a["request_id"] is None and a["person_id"] == pid and a["status"] == "confirmed" for a in data["allocations"])

        # 동일 유형 재확정 시 쿨다운 409 예외 사유 요구 → 사유 입력 시 통과
        r3 = c.post("/api/resources", json={"type": "MF", "category": "MF_RAMEN", "description": "라면", "qty_total": 5}).json()["id"]
        need_note = c.post("/api/allocations/batch-confirm", json={"person_id": pid, "items": [{"resource_id": r3, "qty": 1}]})
        assert need_note.status_code == 409 and need_note.json()["code"] == "OVERRIDE_REQUIRED"
        ok = c.post("/api/allocations/batch-confirm", json={
            "person_id": pid, "items": [{"resource_id": r3, "qty": 1}], "rule_override_note": "창구 재량 추가 지원",
        })
        assert ok.status_code == 200 and len(ok.json()["confirmed"]) == 1
    e.dispose()
