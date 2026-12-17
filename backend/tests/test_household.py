"""가구 단위 관리: 대상자는 가구주('본인')만, 가구원 앞 요청·배부는 가구주에게 귀속, 가구주 제외 시 가구원도 함께."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.models import Allocation, Person, Request
from app.db.session import init_db, make_engine
from app.main import create_app
from app.matching import eligibility as el
from app.matching.context import MatchContext
from app.services import roster as roster_svc
from tests import factories as f
from tests.conftest import EXCEL, ROSTER
from tests.test_roster import KIM, KIM_WIFE, PARK, xlsx


@pytest.fixture()
def client():
    e = make_engine(":memory:")
    init_db(e)
    app = create_app(session_factory=sessionmaker(bind=e, expire_on_commit=False), start_ai=False, require_auth=False)
    with TestClient(app) as c:
        yield c
    e.dispose()


def up(c, data, **form):
    return c.post("/api/io/import", files={"file": ("명부.xlsx", data, "application/octet-stream")}, data=form)


def ids_by_name(c) -> dict[str, int]:
    return {p["name"]: p["id"] for p in c.get("/api/persons", params={"members": "all", "size": 100}).json()["items"]}


def test_is_member_rules(session):
    head = f.person(session, "가장", rrn="540315-1042817", head_rrn="540315-1042817", relation_to_head="본인")
    wife = f.person(session, "부인", rrn="560101-2123456", head_rrn="540315-1042817", relation_to_head="배우자")
    no_rel = f.person(session, "관계없음", rrn="900101-1234567", head_rrn="540315-1042817")
    manual = f.person(session, "직접등록")
    assert [roster_svc.is_member(p) for p in (head, wife, no_rel, manual)] == [False, True, True, False]
    heads = set(session.scalars(select(Person.id).where(roster_svc.head_filter())))
    assert heads == {head.id, manual.id}                     # SQL 조건과 파이썬 판정이 같아야 한다
    assert roster_svc.household_head(session, wife).id == head.id
    assert roster_svc.household_head(session, manual).id == manual.id
    assert [m.id for m in roster_svc.household_members(session, head)] == [wife.id, no_rel.id]


def test_list_shows_heads_with_members_and_search_by_member(client):
    assert up(client, xlsx([KIM, KIM_WIFE, PARK])).status_code == 200
    lst = client.get("/api/persons").json()
    assert lst["total"] == 2
    kim = next(p for p in lst["items"] if p["name"] == "김가장")
    assert [m["name"] for m in kim["members"]] == ["이부인"] and kim["is_member"] is False
    found = client.get("/api/persons", params={"q": "이부인"}).json()      # 가구원 이름 → 그 가구주
    assert [p["name"] for p in found["items"]] == ["김가장"]
    assert client.get("/api/persons", params={"members": "all"}).json()["total"] == 3


def test_member_request_is_attributed_to_head(client):
    up(client, xlsx([KIM, KIM_WIFE, PARK]))
    ids = ids_by_name(client)
    r = client.post("/api/requests", json={"person_id": ids["이부인"], "type": "MF", "detail": "쌀"})
    assert r.status_code == 201, r.text
    assert r.json()["person_id"] == ids["김가장"] and r.json()["member_id"] == ids["이부인"]
    s = client.get(f"/api/persons/{ids['이부인']}/summary").json()
    assert s["head_id"] == ids["김가장"]
    assert client.get(f"/api/persons/{ids['김가장']}/summary").json()["head_id"] is None


def test_drop_head_drops_members_and_restore_brings_them_back(client):
    up(client, xlsx([KIM, KIM_WIFE, PARK]))
    ids = ids_by_name(client)
    d = client.post(f"/api/persons/{ids['김가장']}/drop", json={"reason": "전출"})
    assert d.status_code == 200 and d.json()["members_dropped"] == 1
    dropped = client.get("/api/persons", params={"roster": "dropped", "members": "all"}).json()["items"]
    assert {p["name"] for p in dropped} == {"김가장", "이부인"}
    r = client.post(f"/api/persons/{ids['김가장']}/restore")
    assert r.status_code == 200 and r.json()["members_restored"] == 1
    assert client.get("/api/persons", params={"roster": "dropped", "members": "all"}).json()["total"] == 0


def test_roster_sync_drop_of_missing_head_also_drops_member(client):
    up(client, xlsx([KIM, KIM_WIFE, PARK]))
    pv = client.post("/api/io/preview", files={"file": ("명부.xlsx", xlsx([PARK]), "application/octet-stream")}).json()
    assert pv["diff"]["missing"] == 2
    ok = up(client, xlsx([PARK]), drop_scope="all", expected_missing="2")
    assert ok.status_code == 200, ok.text
    assert client.get("/api/persons", params={"roster": "dropped", "members": "all"}).json()["total"] == 2


def test_rehome_moves_existing_member_records_to_head(session):
    head = f.person(session, "가장", rrn="540315-1042817", head_rrn="540315-1042817", relation_to_head="본인")
    wife = f.person(session, "부인", rrn="560101-2123456", head_rrn="540315-1042817", relation_to_head="배우자")
    req = f.request(session, wife)
    alloc = f.done_alloc(session, wife, request_=req)
    out = roster_svc.rehome_member_records(session)
    assert out == {"requests_moved": 1, "allocations_moved": 1}
    assert (req.person_id, req.member_id) == (head.id, wife.id)
    assert (alloc.person_id, alloc.member_id) == (head.id, wife.id)
    assert roster_svc.rehome_member_records(session) == {"requests_moved": 0, "allocations_moved": 0}   # 다시 돌려도 안전


def test_member_history_counts_toward_head_cooldown(session):
    head = f.person(session, "가장", rrn="540315-1042817", head_rrn="540315-1042817", relation_to_head="본인")
    wife = f.person(session, "부인", rrn="560101-2123456", head_rrn="540315-1042817", relation_to_head="배우자")
    f.done_alloc(session, wife, type_="MF", when=date(2026, 10, 1))          # 가구원 앞 배부 이력
    roster_svc.rehome_member_records(session)
    req = f.request(session, head, type_="MF")
    res = f.resource(session, type_="MF")
    session.commit()
    ctx = MatchContext.build(session, with_vectors=False)
    codes = {v.code for v in el.check(ctx, req, res)}
    assert "COOLDOWN" in codes                                              # 가구주가 받은 것으로 본다


def test_member_request_is_blocked_in_matching(session):
    f.person(session, "가장", rrn="540315-1042817", head_rrn="540315-1042817", relation_to_head="본인")
    wife = f.person(session, "부인", rrn="560101-2123456", head_rrn="540315-1042817", relation_to_head="배우자")
    req = session.get(Request, f.request(session, wife).id)       # 귀속 전 남아 있는 가구원 요청(방어)
    res = f.resource(session)
    session.commit()
    ctx = MatchContext.build(session, with_vectors=False)
    v = {x.code: x for x in el.check(ctx, req, res)}
    assert "PERSON_MEMBER" in v and not v["PERSON_MEMBER"].overridable


def test_full_test_data_with_roster_attributes_member_records_to_heads(session):
    """data/ 의 명부까지 4종을 모두 가져오면 대상자는 가구주뿐이고, 가구원 앞 요청·배부는 가구주 몫이 된다."""
    from app.io.excel_import import import_all

    out = import_all(session, {"roster": ROSTER, **EXCEL})
    session.commit()
    assert out["results"]["roster"]["added"] == 258
    persons = list(session.scalars(select(Person)))
    heads = [p for p in persons if not roster_svc.is_member(p)]
    assert len(heads) == 114 and not any(p.history_only for p in persons)     # 배부 이력의 사람도 모두 명부에 있다
    reqs = list(session.scalars(select(Request)))
    assert len(reqs) == 120
    by_id = {p.id: p for p in persons}
    assert all(not roster_svc.is_member(by_id[r.person_id]) for r in reqs)   # 요청은 모두 가구주 앞
    from_members = [r for r in reqs if r.member_id]
    assert len(from_members) == 12
    assert all(by_id[r.member_id].head_rrn == by_id[r.person_id].rrn for r in from_members)
    allocs = list(session.scalars(select(Allocation)))
    assert len(allocs) == 80 and all(not roster_svc.is_member(by_id[a.person_id]) for a in allocs)


def test_person_detail_returns_members_and_head(client):
    assert up(client, xlsx([KIM, KIM_WIFE, PARK])).status_code == 200
    ids = ids_by_name(client)
    head_id, wife_id = ids["김가장"], ids["이부인"]

    # 가구주 단건 상세 조회 → 소속 가구원 목록 포함(자격·장애·연락처·마스킹 주민번호 포함), head는 None
    h = client.get(f"/api/persons/{head_id}")
    assert h.status_code == 200, h.text
    hj = h.json()
    assert hj["is_member"] is False and hj["head"] is None
    assert len(hj["members"]) == 1
    m = hj["members"][0]
    assert m["id"] == wife_id and m["name"] == "이부인" and m["relation_to_head"] == "배우자"
    assert m["rrn_display"] == "560101-2******"
    assert m["qualification"] == "기초생계급여"

    # 가구원 단건 상세 조회 → is_member=True, members=[], head에 가구주 요약 포함
    w = client.get(f"/api/persons/{wife_id}")
    assert w.status_code == 200, w.text
    wj = w.json()
    assert wj["is_member"] is True and wj["members"] == []
    assert wj["head"]["id"] == head_id and wj["head"]["name"] == "김가장"
    assert wj["head"]["rrn_display"] == "540315-1******"

    # 존재하지 않는 ID는 404
    assert client.get("/api/persons/999999").status_code == 404
