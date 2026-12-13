"""명부 수시 현행화: 비교 미리보기 → 추가·변경·복원·없어짐, 명단 제외(자원 연계 제외), 자동 복원, 일부 시트 안전장치."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.models import Allocation, Person, Request, Resource
from app.db.session import init_db, make_engine
from app.io.excel_import import RosterConfirmError, import_file, preview_file
from app.main import create_app
from app.services.settings import update_settings
from app.matching import eligibility as el
from app.matching.context import MatchContext
from app.matching.engine import candidates_for_resource
from tests.test_roster import KIM, KIM_WIFE, PARK, xlsx

NEW = ["다동", "기초주거급여", 1, "최신규", "700707-1234567", "본인", "최신규", "700707-1234567", "서울시 다동 3-3",
       "", "", "", "", "010-4444-4444", ""]


def kim_changed():
    row = list(KIM)
    row[13] = "010-9999-9999"          # 모바일번호
    row[1] = "기초의료급여"             # 자격명
    return row


def base(session):
    import_file(session, xlsx([KIM, KIM_WIFE, PARK]))
    session.commit()
    return {p.name: p for p in session.query(Person)}


def park_with_requests(session, park):
    """박엄마에게 열린 요청 + 초안 배부 1건 + 확정(미배부) 1건을 만든다."""
    res = Resource(type="MF", category="MF_RICE", description="백미 10kg", qty_total=5, month="2026-11")
    session.add(res)
    session.flush()
    req = Request(person_id=park.id, type="MF", detail="쌀 필요", status="open", month="2026-11")
    req2 = Request(person_id=park.id, type="MF", detail="이전 요청", status="matched", month="2026-11")
    session.add_all([req, req2])
    session.flush()
    session.add_all([
        Allocation(resource_id=res.id, request_id=req.id, person_id=park.id, type="MF", description="백미 10kg",
                   status="draft", month="2026-11"),
        Allocation(resource_id=res.id, request_id=req2.id, person_id=park.id, type="MF", description="백미 10kg",
                   status="confirmed", month="2026-11"),
    ])
    session.commit()
    return res, req


def test_preview_reports_added_changed_missing_without_touching_db(session):
    people = base(session)
    update_settings(session, {"mask_rrn": True})
    session.commit()
    pv = preview_file(xlsx([kim_changed(), KIM_WIFE, NEW]), s=session)
    d = pv["diff"]
    assert (d["added"], d["updated"], d["unchanged"], d["restored"], d["missing"]) == (1, 1, 1, 0, 1)
    assert d["added_list"][0]["name"] == "최신규" and d["added_list"][0]["rrn_display"] == "700707-1******"
    ch = {c["field"]: (c["before"], c["after"]) for c in d["changed_list"][0]["changes"]}
    assert ch["mobile"] == ("010-1111-1111", "010-9999-9999")
    assert ch["qualifications"] == ("기초생계급여", "기초의료급여")
    assert d["missing_list"][0]["name"] == "박엄마" and d["missing_list"][0]["rrn_display"] == "850505-2******"
    assert "2345678" not in json.dumps(d, ensure_ascii=False)         # 비교 결과에도 원문 주민번호 없음
    session.expire_all()                                                # 미리보기는 DB 를 바꾸지 않는다
    assert session.query(Person).count() == 3
    assert session.get(Person, people["김가장"].id).mobile == "010-1111-1111"


def test_import_default_only_reports_missing(session):
    people = base(session)
    out = import_file(session, xlsx([kim_changed(), KIM_WIFE, NEW]))
    session.commit()
    assert (out["added"], out["updated"], out["missing"], out["dropped"]) == (1, 1, 1, 0)
    assert session.get(Person, people["박엄마"].id).roster_status == ""      # 확인 없이 분류하지 않음
    assert session.get(Person, people["김가장"].id).mobile == "010-9999-9999"


def test_drop_missing_requires_matching_confirmation(session):
    people = base(session)
    with pytest.raises(RosterConfirmError):
        import_file(session, xlsx([KIM, KIM_WIFE]), drop_scope="all", expected_missing=None)
    with pytest.raises(RosterConfirmError):
        import_file(session, xlsx([KIM, KIM_WIFE]), drop_scope="all", expected_missing=2)
    session.rollback()
    assert session.get(Person, people["박엄마"].id).roster_status == ""


def test_dropped_person_is_excluded_from_matching_and_kept(session):
    people = base(session)
    park = people["박엄마"]
    res, req = park_with_requests(session, park)
    ctx = MatchContext.build(session, month="2026-11")
    assert req.id in ctx.requests

    out = import_file(session, xlsx([KIM, KIM_WIFE]), drop_scope="all", expected_missing=1)
    session.commit()
    assert (out["dropped"], out["drafts_removed"]) == (1, 1)
    assert [p["description"] for p in out["pending_confirmed"]] == ["백미 10kg"]   # 확정 대기는 지우지 않고 알림
    p = session.get(Person, park.id)
    assert p.roster_status == "dropped" and "명부 엑셀에서 빠짐" in p.dropped_reason and p.dropped_at
    assert session.query(Allocation).filter_by(person_id=park.id, status="draft").count() == 0
    assert session.query(Allocation).filter_by(person_id=park.id, status="confirmed").count() == 1
    assert session.query(Request).filter_by(person_id=park.id).count() == 2       # 요청·이력 보존

    ctx = MatchContext.build(session, month="2026-11")
    assert req.id not in ctx.requests                                             # 보드·자동 배치·후보에서 제외
    assert all(c["person_id"] != park.id for c in candidates_for_resource(ctx, res.id))
    probe = Request(id=-1, person_id=park.id, type="MF", status="open", month="2026-11")   # 상담 화면 시뮬레이션
    codes = [v.code for v in el.check(ctx, probe, ctx.resources[res.id])]
    assert "PERSON_DROPPED" in codes
    assert not next(v for v in el.check(ctx, probe, ctx.resources[res.id]) if v.code == "PERSON_DROPPED").overridable


def test_reappearing_person_is_restored_automatically(session):
    people = base(session)
    park = people["박엄마"]
    _, req = park_with_requests(session, park)
    import_file(session, xlsx([KIM, KIM_WIFE]), drop_scope="all", expected_missing=1)
    session.commit()

    back = list(PARK)
    back[13] = "010-7777-7777"
    pv = preview_file(xlsx([KIM, KIM_WIFE, back]), s=session)["diff"]
    assert pv["restored"] == 1 and pv["restored_list"][0]["name"] == "박엄마" and pv["missing"] == 0
    out = import_file(session, xlsx([KIM, KIM_WIFE, back]))
    session.commit()
    assert (out["restored"], out["added"], out["updated"]) == (1, 0, 0)
    p = session.get(Person, park.id)
    assert (p.roster_status, p.dropped_reason, p.dropped_at, p.mobile) == ("", "", None, "010-7777-7777")
    assert req.id in MatchContext.build(session, month="2026-11").requests          # 다시 자원 연계 대상


def test_partial_sheet_safeguard(session):
    """다른 동 명단을 빼고 '가동'만 올리면: 전체 누락은 크게 경고, 행정동 범위로만 분류할 수 있다."""
    base(session)
    import_file(session, xlsx([NEW]))                  # 다동 1명 추가 → 지원 대상 4명
    session.commit()
    d = preview_file(xlsx([KIM, KIM_WIFE]), s=session)["diff"]
    sg = d["safeguard"]
    assert sg["active_roster"] == 4 and sg["missing_all"] == 2 and sg["file_districts"] == ["가동"]
    assert sg["missing_in_file_districts"] == 0                      # 나동·다동은 파일에 없는 동 → 범위 밖
    assert {m["name"]: m["in_file_district"] for m in d["missing_list"]} == {"박엄마": False, "최신규": False}
    out = import_file(session, xlsx([KIM, KIM_WIFE]), drop_scope="districts", expected_missing=0)
    session.commit()
    assert out["dropped"] == 0 and session.query(Person).filter_by(roster_status="dropped").count() == 0

    many = [["가동", "기초생계급여", 1, f"사람{i}", f"6001{i:02d}-1000000", "본인", f"사람{i}", f"6001{i:02d}-1000000",
             "", "", "", "", "", "", ""] for i in range(1, 11)]
    import_file(session, xlsx(many))
    session.commit()
    sg = preview_file(xlsx(many[:2]), s=session)["diff"]["safeguard"]       # 14명 중 12명이 빠짐
    assert sg["large_drop"] is True


# ---------------- API ----------------
@pytest.fixture()
def client():
    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False, require_auth=False)
    with TestClient(app) as c:
        yield c
    e.dispose()


def up(c, url, data, **form):
    return c.post(url, files={"file": ("명부.xlsx", data, "application/octet-stream")}, data=form)


def test_api_review_flow_drop_and_restore(client):
    client.put("/api/settings", json={"mask_rrn": True})
    assert up(client, "/api/io/import", xlsx([KIM, KIM_WIFE, PARK])).status_code == 200
    pv = up(client, "/api/io/preview", xlsx([KIM, KIM_WIFE]))
    assert pv.status_code == 200 and pv.json()["diff"]["missing"] == 1
    assert "2345678" not in pv.text

    stale = up(client, "/api/io/import", xlsx([KIM, KIM_WIFE]), drop_scope="all", expected_missing="0")
    assert stale.status_code == 409
    ok = up(client, "/api/io/import", xlsx([KIM, KIM_WIFE]), drop_scope="all", expected_missing="1")
    assert ok.status_code == 200, ok.text
    assert ok.json()["dropped"] == 1

    dropped = client.get("/api/persons?roster=dropped").json()
    assert dropped["total"] == 1 and dropped["items"][0]["roster_status"] == "dropped"
    assert client.get("/api/persons?roster=active").json()["total"] == 1          # 대상자는 가구주만
    assert client.get("/api/persons?roster=active&members=all").json()["total"] == 2
    pid = dropped["items"][0]["id"]

    r = client.post(f"/api/persons/{pid}/restore")
    assert r.status_code == 200 and r.json()["roster_status"] == ""
    assert client.post(f"/api/persons/{pid}/restore").status_code == 409
    d = client.post(f"/api/persons/{pid}/drop", json={"reason": "전출"})
    assert d.status_code == 200 and d.json()["person"]["dropped_reason"] == "전출"

    again = up(client, "/api/io/import", xlsx([KIM, KIM_WIFE, PARK]))                  # 엑셀에 다시 나오면 자동 복원
    assert again.json()["restored"] == 1
    assert client.get("/api/persons?roster=dropped").json()["total"] == 0
