from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.session import init_db, make_engine
from app.main import create_app
from tests.conftest import EXCEL


@pytest.fixture()
def client():
    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False, require_auth=False)
    with TestClient(app) as c:
        yield c
    e.dispose()


def upload(c, kind):
    with open(EXCEL[kind], "rb") as f:
        return c.post("/api/io/import", files={"file": (EXCEL[kind].name, f, "application/octet-stream")})


@pytest.fixture()
def loaded(client):
    for k in ("beneficiaries", "resources", "allocations"):
        r = upload(client, k)
        assert r.status_code == 200, r.text
    return client


def test_import_endpoint_and_report(client):
    r = upload(client, "beneficiaries")
    j = r.json()
    assert j["kind"] == "beneficiaries" and j["requests_created"] == 120 and j["persons_created"] == 120
    assert j["unmapped_headers"] == []
    upload(client, "resources"); r = upload(client, "allocations")
    rep = r.json()["report"]
    assert rep["totals"] == {"persons": 120, "requests": 120, "resources": 40, "donors": 40, "allocations": 80}
    assert rep["allocation_link"]["resource_link_rate"] == 1.0
    assert client.get("/api/io/report").json()["request_status"] == {"open": 52, "fulfilled": 68}


def test_import_rejects_non_excel_and_garbage(client):
    assert client.post("/api/io/import", files={"file": ("a.txt", b"hi")}).status_code == 415
    assert client.post("/api/io/import", files={"file": ("a.xlsx", b"not-excel")}).status_code == 422


def test_board_payload_shows_real_names(loaded):
    b = loaded.get("/api/board", params={"month": "2026-11"}).json()
    assert b["month"] == "2026-11" and len(b["requests"]) == 52 and b["resources"]
    assert not any("○" in r["name"] for r in b["requests"])         # 이름을 비식별 처리하지 않는다
    # 예전 DB에 마스킹 설정이 저장돼 있어도 실명으로 표시된다
    loaded.put("/api/settings", json={"mask_personal_info": True})
    assert not any("○" in r["name"] for r in loaded.get("/api/board").json()["requests"])
    assert not any("○" in p["name"] for p in loaded.get("/api/persons").json()["items"])
    assert not any("○" in a["person_name"] for a in loaded.get("/api/allocations").json()["items"])
    assert b["requests"] == sorted(b["requests"], key=lambda r: (-r["wait_days"], r["id"]))


def test_candidates_both_directions(loaded):
    b = loaded.get("/api/board").json()
    res = b["resources"][0]
    c = loaded.post("/api/match/candidates", json={"resource_id": res["id"]}).json()
    assert c["direction"] == "resource" and len(c["items"]) == 52
    first = c["items"][0]
    assert first["eligible"] and "chips" in first and len(first["chips"]) == 3
    req = b["requests"][0]
    c2 = loaded.post("/api/match/candidates", json={"request_id": req["id"]}).json()
    assert c2["direction"] == "request" and c2["items"]
    assert loaded.post("/api/match/candidates", json={}).status_code == 422
    assert loaded.post("/api/match/candidates", json={"resource_id": 99999}).status_code == 404


def test_candidates_with_requests_for_instant_allotment(loaded):
    """입고 즉시 배분 창: 자원 기준 후보에 요청자 정보와 자원 현황을 함께 싣는다."""
    res = loaded.get("/api/board").json()["resources"][0]
    c = loaded.post("/api/match/candidates", json={"resource_id": res["id"], "with_requests": True}).json()
    assert c["resource"]["id"] == res["id"] and "qty_free" in c["resource"]
    first = c["items"][0]
    assert first["request"]["id"] == first["request_id"] and first["request"]["name"]
    plain = loaded.post("/api/match/candidates", json={"resource_id": res["id"]}).json()
    assert "resource" not in plain and "request" not in plain["items"][0]


def _eligible_pair(c):
    b = c.get("/api/board").json()
    for res in b["resources"]:
        for it in c.post("/api/match/candidates", json={"resource_id": res["id"]}).json()["items"]:
            if it["eligible"]:
                return res, it
    raise AssertionError("적격 쌍 없음")


def test_draft_commit_flow(loaded):
    res, it = _eligible_pair(loaded)
    r = loaded.post("/api/allocations/drafts", json={"request_id": it["request_id"], "resource_id": res["id"]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "draft" and d["score"] > 0
    b = loaded.get("/api/board").json()
    assert len(b["drafts"]) == 1 and b["drafts"][0]["id"] == d["id"]
    assert [x for x in b["requests"] if x["id"] == it["request_id"]][0]["draft_ids"] == [d["id"]]
    assert [x for x in b["resources"] if x["id"] == res["id"]][0]["qty_drafted"] == 1

    p = loaded.patch(f"/api/allocations/drafts/{d['id']}", json={"qty": 2}).json()
    assert p["qty"] == 2
    cm = loaded.post("/api/allocations/commit", json={"expected_versions": {res["id"]: res["version"]}}).json()
    assert cm["confirmed"] == [d["id"]] and not cm["conflicts"]
    b2 = loaded.get("/api/board").json()
    assert not b2["drafts"] and any(x["id"] == d["id"] for x in b2["confirmed"])
    assert it["request_id"] not in {x["id"] for x in b2["requests"]}      # 요청 충족 → 보드에서 사라짐
    after = [x for x in b2["resources"] if x["id"] == res["id"]][0]
    assert after["qty_allocated"] == res["qty_allocated"] + 2 and after["version"] == res["version"] + 1


def test_override_flow_returns_409_then_accepts_note(loaded):
    # 이미 배부 이력이 있는(쿨다운 걸릴) 사람을 찾는다: 후보 중 부적격 + 예외 가능
    b = loaded.get("/api/board").json()
    for res in b["resources"]:
        items = loaded.post("/api/match/candidates", json={"resource_id": res["id"]}).json()["items"]
        bad = [i for i in items if not i["eligible"] and i["overridable"]]
        if bad:
            break
    assert bad, "예외 가능한 부적격 후보가 없음"
    body = {"request_id": bad[0]["request_id"], "resource_id": res["id"]}
    r = loaded.post("/api/allocations/drafts", json=body)
    assert r.status_code == 409 and r.json()["code"] == "OVERRIDE_REQUIRED" and r.json()["violations"]
    r2 = loaded.post("/api/allocations/drafts", json={**body, "rule_override_note": "현장 확인 후 예외"})
    assert r2.status_code == 200 and r2.json()["rule_override_note"] == "현장 확인 후 예외" and r2.json()["violations"]


def test_hard_violation_is_422(loaded):
    res, it = _eligible_pair(loaded)
    loaded.patch(f"/api/resources/{res['id']}", json={"expires_at": "2020-01-01"})
    r = loaded.post("/api/allocations/drafts", json={"request_id": it["request_id"], "resource_id": res["id"],
                                                      "rule_override_note": "무시"})
    assert r.status_code == 422 and r.json()["code"] == "NOT_ALLOWED"


def test_autopilot_endpoint_and_acceptance(loaded):
    out = loaded.post("/api/match/autopilot", json={"strategy": 0.3}).json()
    assert out["stats"]["assigned"] > 0 and not out["skipped"]
    b = loaded.get("/api/board").json()
    assert len(b["drafts"]) == out["stats"]["assigned"]
    assert all(d["source"] == "ai" and d["reason_text"] for d in b["drafts"])
    first = b["drafts"][0]["id"]
    assert loaded.delete(f"/api/allocations/drafts/{first}").json()["ok"]
    k = loaded.get(f"/api/batches/{out['batch_id']}/acceptance").json()
    assert k["rejected"] == 1
    cm = loaded.post("/api/allocations/commit", json={}).json()
    assert len(cm["confirmed"]) == out["stats"]["assigned"] - 1


def test_move_draft_endpoint(loaded):
    res, it = _eligible_pair(loaded)
    items = [i for i in loaded.post("/api/match/candidates", json={"resource_id": res["id"]}).json()["items"] if i["eligible"]]
    d = loaded.post("/api/allocations/drafts", json={"request_id": items[0]["request_id"], "resource_id": res["id"]}).json()
    mv = loaded.post(f"/api/allocations/drafts/{d['id']}/move", json={"request_id": items[1]["request_id"]})
    assert mv.status_code == 200 and mv.json()["request_id"] == items[1]["request_id"]
    assert loaded.delete(f"/api/allocations/drafts/{d['id']}").status_code == 422   # 옛 초안은 사라짐


def test_resource_color_set_on_create_and_update(client):
    base = {"type": "MF", "category": "MF_RICE", "description": "백미", "qty_total": 3}
    assert client.post("/api/resources", json=base).json()["color"] == ""                     # 기본: 색 없음
    made = client.post("/api/resources", json={**base, "color": "sky"})
    assert made.status_code == 201 and made.json()["color"] == "sky"
    rid = made.json()["id"]
    assert client.patch(f"/api/resources/{rid}", json={"color": "rose"}).json()["color"] == "rose"
    assert client.patch(f"/api/resources/{rid}", json={"color": ""}).json()["color"] == ""   # 기본으로 되돌리기
    assert client.post("/api/resources", json={**base, "color": "#ff0000"}).status_code == 422
    assert client.patch(f"/api/resources/{rid}", json={"color": "neon"}).status_code == 422


def test_crud_persons_requests_resources(client):
    p = client.post("/api/persons", json={"name": "신규대상", "protection_class": "기초수급", "district": "가동"}).json()
    assert p["name"] == "신규대상" and client.post("/api/persons", json={"name": "x", "protection_class": "이상"}).status_code == 422
    r = client.post("/api/requests", json={"person_id": p["id"], "type": "식사식품지원", "detail": "쌀이 필요합니다"})
    assert r.status_code == 201 and r.json()["type"] == "MF" and r.json()["status"] == "open"
    assert client.post("/api/requests", json={"person_id": p["id"], "type": "XX"}).status_code == 422
    res = client.post("/api/resources", json={"donor": {"name": "후원자", "addr": "서구 가동 1번지"}, "type": "MF",
                                              "category": "MF_RICE", "description": "백미 10kg", "unit_price": 30000, "qty_total": 5})
    assert res.status_code == 201 and res.json()["category_label"] == "쌀·곡류"
    rid = res.json()["id"]
    assert client.post("/api/resources", json={"type": "MF", "category": "HS_FUEL", "qty_total": 1}).status_code == 422
    assert client.patch(f"/api/resources/{rid}", json={"qty_total": 8}).json()["qty_total"] == 8
    assert client.get("/api/persons", params={"q": "신규"}).json()["total"] == 1
    # 배부 이력이 생기면 삭제 불가, 재고는 배부량 미만으로 못 줄임
    draft = client.post("/api/allocations/drafts", json={"request_id": r.json()["id"], "resource_id": rid}).json()
    client.post("/api/allocations/commit", json={})
    assert client.patch(f"/api/resources/{rid}", json={"qty_total": 0}).status_code == 422
    assert client.delete(f"/api/resources/{rid}").status_code == 409
    assert client.delete(f"/api/persons/{p['id']}").status_code == 409
    assert client.get("/api/allocations", params={"status": "confirmed"}).json()["total"] == 1
    assert draft["id"]


def test_settings_roundtrip_and_validation(client):
    s = client.get("/api/settings").json()
    assert s["max_monthly_allocations"] == 2 and abs(sum(s["weights"].values()) - 1) < 1e-9
    s2 = client.put("/api/settings", json={"max_monthly_allocations": 3, "weights": {"need": 1, "urgency": 1, "vulnerability": 1, "fairness": 1, "proximity": 1}}).json()
    assert s2["max_monthly_allocations"] == 3 and all(abs(v - 0.2) < 1e-9 for v in s2["weights"].values())
    assert client.put("/api/settings", json={"max_monthly_allocations": 0}).status_code == 422
    assert client.put("/api/settings", json={"strategy": 2}).status_code == 422
    assert client.get("/api/audit", params={"action": "settings"}).json()["total"] == 1


def test_monthly_limit_setting_changes_board_eligibility(loaded):
    client = loaded
    client.put("/api/settings", json={"max_monthly_allocations": 1})
    b = client.get("/api/board").json()
    res = b["resources"][0]
    ok = [i for i in client.post("/api/match/candidates", json={"resource_id": res["id"]}).json()["items"] if i["eligible"]]
    first = client.post("/api/allocations/drafts", json={"request_id": ok[0]["request_id"], "resource_id": res["id"]}).json()
    # 같은 사람의 다른 요청이 있다면 MONTH_LIMIT. (사람당 요청 1건이면 요청 자체가 REQUEST_DRAFTED)
    again = client.post("/api/match/candidates", json={"resource_id": res["id"]}).json()["items"]
    me = [i for i in again if i["request_id"] == ok[0]["request_id"]][0]
    assert not me["eligible"] and first["id"]


def test_export_roundtrip_reimport(loaded):
    r = loaded.get("/api/io/export", params={"kind": "all"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = openpyxl.load_workbook(BytesIO(r.content))
    assert [ws.title for ws in wb] == ["대상자", "자원", "배부현황"]
    assert wb["대상자"].max_row == 121 and wb["자원"].max_row == 41 and wb["배부현황"].max_row == 81
    # 새 DB 에 시트별로 다시 가져오면 같은 규모로 복원
    e = make_engine(":memory:"); init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    with TestClient(create_app(session_factory=sf, start_ai=False, require_auth=False)) as c2:
        for name in ("beneficiaries", "resources", "allocations"):
            single = loaded.get("/api/io/export", params={"kind": name}).content
            res = c2.post("/api/io/import", files={"file": (f"{name}.xlsx", single)})
            assert res.status_code == 200, res.text
        rep = c2.get("/api/io/report").json()
        assert rep["totals"]["requests"] == 120 and rep["totals"]["resources"] == 40 and rep["totals"]["allocations"] == 80
        assert rep["request_status"] == {"open": 52, "fulfilled": 68}
        # 내보내기 → 재가져오기 후에도 대상자 성별·생년월일 보존 확인
        reimported_people = c2.get("/api/persons", params={"size": 200}).json()["items"]
        non_hist = [p for p in reimported_people if not p["history_only"]]
        assert len(non_hist) == 120
        assert all(p["gender"] in ("남", "여") and p["birth_date"] for p in non_hist)
    e.dispose()


def test_distribution_sheet_for_print(loaded):
    loaded.post("/api/match/autopilot", json={})
    loaded.post("/api/allocations/commit", json={})
    r = loaded.get("/api/io/export", params={"kind": "distribution", "month": "2026-11"})
    ws = openpyxl.load_workbook(BytesIO(r.content)).active
    assert [c.value for c in ws[1]][-1] == "수령 확인(서명)" and ws.max_row > 1
    assert loaded.get("/api/io/export", params={"kind": "nope"}).status_code == 422


def test_dashboard_and_review_inbox(loaded):
    d = loaded.get("/api/dashboard").json()
    assert d["counts"]["open_requests"] == 52 and len(d["briefing"]["lines"]) >= 3
    assert {x["type"] for x in d["demand_supply"]} == {"MF", "HS", "CS", "ES", "MD", "OS"}
    assert loaded.get("/api/review").json()["count"] == 0     # AI 미실행 → 검토함 비어 있음
    assert loaded.get("/api/health").json()["ok"] and loaded.get("/api/codes").json()["types"]


def test_cancel_and_deliver(loaded):
    loaded.post("/api/match/autopilot", json={})
    cm = loaded.post("/api/allocations/commit", json={}).json()
    aid = cm["confirmed"][0]
    assert loaded.post(f"/api/allocations/{aid}/deliver").json()["status"] == "delivered"
    r = loaded.post(f"/api/allocations/{aid}/cancel", params={"reason": "오배송"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert loaded.post(f"/api/allocations/{aid}/cancel").status_code == 422


def test_ai_endpoints_degrade_gracefully_without_ollama(loaded):
    st = loaded.get("/api/ai/status").json()
    assert st["enabled"] is False and st["available"] is False
    p = loaded.post("/api/ai/parse/request", json={"text": "독거 어르신인데 쌀과 난방비가 필요해요", "type_hint": "MF"}).json()
    assert p["source"] == "fallback" and {n["category"] for n in p["needs"]} >= {"MF_RICE", "HS_FUEL"}
    assert "독거" in p["tags"] and "고령" in p["tags"]
    m = loaded.post("/api/ai/map-headers", json={"kind": "beneficiaries", "headers": ["수혜자명", "이상한열"]}).json()
    assert m["suggestions"].get("수혜자명") == "name" and "이상한열" in m["unmapped"]
    b = loaded.get("/api/board").json()
    ex = loaded.get("/api/ai/explain", params={"request_id": b["requests"][0]["id"], "resource_id": b["resources"][0]["id"]}).json()
    assert ex["text"] and ex["source"] == "rule"


def test_backup_endpoints(client, tmp_path, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "BACKUP_DIR", tmp_path)
    assert client.get("/api/backups").json() == []
    r = client.post("/api/backup")
    assert r.status_code in (200, 409)       # 메모리 DB 에는 파일이 없어 409


# ---------------- 엑셀 헤더 매핑(미리보기 → 확인 → 가져오기) ----------------
def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    wb.active.append(headers)
    for r in rows:
        wb.active.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


UNKNOWN_HEADERS = ["수혜자성함", "거주지역", "보호구분", "요청유형", "세부요청내용", "해결여부", "요청일"]
UNKNOWN_ROWS = [["가나다", "서부동", "기초수급", "식사식품지원", "쌀이 필요해요", "N", "2026-11-01"],
                ["라마바", "동부동", "일반", "주거관련지원", "도배", "N", "2026-11-02"]]


def test_excel_preview_suggests_mapping_for_unknown_headers(client):
    pv = client.post("/api/io/preview", files={"file": ("x.xlsx", _xlsx(UNKNOWN_HEADERS, UNKNOWN_ROWS))}).json()
    assert pv["kind"] == "beneficiaries" and pv["rows"] == 2
    assert pv["unmapped_headers"] == ["수혜자성함", "거주지역"]
    assert pv["suggestions"]["suggestions"] == {"수혜자성함": "name", "거주지역": "district"}
    offered = {f["field"] for f in pv["fields"]}
    assert {"name", "district"} <= offered and "type" not in offered      # 이미 채워진 항목(type)은 선택지에서 제외
    # 미리보기는 DB 를 바꾸지 않는다
    assert client.get("/api/io/report").json()["totals"]["persons"] == 0


def test_excel_import_with_confirmed_mapping_and_validation(client):
    f = {"file": ("x.xlsx", _xlsx(UNKNOWN_HEADERS, UNKNOWN_ROWS))}
    # 매핑 없이 가져오면 이름이 비어 있어 모두 invalid 행으로 처리된다
    r0 = client.post("/api/io/import", files=f).json()
    assert r0["persons_created"] == 0 and r0["invalid_rows"] == 2 and r0["unmapped_headers"] == ["수혜자성함", "거주지역"]
    # 사용자가 확인한 매핑으로 가져오기
    import json as _json
    r = client.post("/api/io/import", files=f, data={"mapping": _json.dumps({"수혜자성함": "name", "거주지역": "district"})}).json()
    assert r["persons_created"] == 2 and r["requests_created"] == 2 and r["unmapped_headers"] == []
    assert r["applied_mapping"] == {"수혜자성함": "name", "거주지역": "district"}
    people = client.get("/api/persons", params={"reveal": True}).json()["items"]
    assert {(p["name"], p["district"]) for p in people} == {("가나다", "서부동"), ("라마바", "동부동")}
    # 알 수 없는 필드로의 매핑·잘못된 형식은 거부
    assert client.post("/api/io/import", files=f, data={"mapping": _json.dumps({"수혜자성함": "is_admin"})}).status_code == 422
    assert client.post("/api/io/import", files=f, data={"mapping": "[1,2]"}).status_code == 422
    assert client.post("/api/io/import", files=f, data={"mapping": "{not json"}).status_code == 422
    # "ignore" 는 무시 처리
    r3 = client.post("/api/io/import", files=f, data={"mapping": _json.dumps({"수혜자성함": "name", "거주지역": "ignore"})}).json()
    assert r3["applied_mapping"] == {"수혜자성함": "name"}


def test_excel_preview_rejects_unknown_sheet(client):
    r = client.post("/api/io/preview", files={"file": ("x.xlsx", _xlsx(["가", "나"], [[1, 2]]))})
    assert r.status_code == 422


def test_mapping_cannot_overwrite_already_filled_field(client):
    """실제 사례: AI가 '담당자 메모'를 '세부 내용'으로 추천 → 이미 세부요청내용 열이 있어 실제 데이터를 덮어쓰게 된다."""
    import json as _json
    headers = UNKNOWN_HEADERS + ["담당자 메모"]
    rows = [r + ["전화 확인 완료"] for r in UNKNOWN_ROWS]
    f = {"file": ("x.xlsx", _xlsx(headers, rows))}
    pv = client.post("/api/io/preview", files=f).json()
    offered = {x["field"] for x in pv["fields"]}
    assert "detail" not in offered and "type" not in offered and "name" in offered    # 채워진 항목은 선택지에서 제외
    assert "담당자 메모" in pv["unmapped_headers"] and "detail" not in pv["suggestions"]["suggestions"].values()
    bad = client.post("/api/io/import", files=f, data={"mapping": _json.dumps({"수혜자성함": "name", "담당자 메모": "detail"})})
    assert bad.status_code == 422 and "이미" in bad.json()["detail"]
    # 같은 필드에 두 열을 연결하는 것도 거부
    dup = client.post("/api/io/import", files=f, data={"mapping": _json.dumps({"수혜자성함": "name", "거주지역": "name"})})
    assert dup.status_code == 422
    ok = client.post("/api/io/import", files=f, data={"mapping": _json.dumps({"수혜자성함": "name", "담당자 메모": "ignore"})}).json()
    assert ok["requests_created"] == 2
    detail = {r["detail"] for r in client.get("/api/requests").json()["items"]}
    assert detail == {"쌀이 필요해요", "도배"}        # 메모가 요청 내용을 덮어쓰지 않았음


def test_review_humanizes_codes_and_updates_type_on_accept(client):
    from . import factories as f
    with client.app.state.session_factory() as s:
        res = f.resource(s, "ES", "ES_APPLIANCE", desc="의료용품")
        res.ai_category = "MD_SUPPLY"
        res.review_reason = "분류(ES_APPLIANCE)와 내용('의료용품')이 어긋남 → AI 제안: MD_SUPPLY"
        rid = res.id
        s.commit()

    inbox = client.get("/api/review").json()
    assert inbox["count"] == 1
    item = inbox["items"][0]
    assert "가전제품" in item["reason"] and "의료용품" in item["reason"]
    assert "ES_APPLIANCE" not in item["reason"] and "MD_SUPPLY" not in item["reason"]
    assert item["detail"]["ai_category_label"] == "의료용품"

    assert client.post(f"/api/review/resource/{rid}/resolve", json={"action": "accept_ai"}).status_code == 200
    updated = client.get("/api/resources").json()["items"][0]
    assert updated["type"] == "MD" and updated["category"] == "MD_SUPPLY" and updated["reviewed"] is True
    by_code = client.get("/api/resources", params={"q": f"자원-{rid:05d}"}).json()["items"]
    assert len(by_code) == 1 and by_code[0]["id"] == rid


def test_registry_list_sorting(loaded):
    # 대상자 이름 오름차순 / 내림차순
    p_asc = [x["name"] for x in loaded.get("/api/persons", params={"sort": "name", "order": "asc", "reveal": True}).json()["items"]]
    p_desc = [x["name"] for x in loaded.get("/api/persons", params={"sort": "name", "order": "desc", "reveal": True}).json()["items"]]
    assert p_asc == sorted(p_asc) and p_desc == sorted(p_desc, reverse=True)

    # 요청일 오름차순 / 내림차순
    r_asc = [x["requested_at"] for x in loaded.get("/api/requests", params={"sort": "requested_at", "order": "asc"}).json()["items"]]
    r_desc = [x["requested_at"] for x in loaded.get("/api/requests", params={"sort": "requested_at", "order": "desc"}).json()["items"]]
    assert r_asc == sorted(r_asc) and r_desc == sorted(r_desc, reverse=True)

    # 자원 ID 및 기탁자 정렬
    res_asc = [x["id"] for x in loaded.get("/api/resources", params={"sort": "id", "order": "asc"}).json()["items"]]
    assert res_asc == sorted(res_asc)
    donors_desc = [x["donor"]["name"] for x in loaded.get("/api/resources", params={"sort": "donor", "order": "desc", "reveal": True}).json()["items"] if x["donor"]]
    assert donors_desc == sorted(donors_desc, reverse=True)

    # 배부 금액 오름차순 / 내림차순
    a_asc = [x["amount"] for x in loaded.get("/api/allocations", params={"sort": "amount", "order": "asc"}).json()["items"]]
    a_desc = [x["amount"] for x in loaded.get("/api/allocations", params={"sort": "amount", "order": "desc"}).json()["items"]]
    assert a_asc == sorted(a_asc) and a_desc == sorted(a_desc, reverse=True)


def test_catalog_resource_types_and_categories_crud(client):
    # 기본 유형 6종 조회
    cat0 = client.get("/api/catalog").json()
    assert len(cat0["types"]) == 6

    # 새 유형 추가 (자동 코드 + 기본 기타 세부분류 생성)
    r = client.post("/api/catalog/types", json={"name": "교육지원", "short": "교육", "icon": "book-open"})
    assert r.status_code == 201
    added_type = next(t for t in r.json()["types"] if t["name"] == "교육지원")
    tcode = added_type["code"]
    assert added_type["short"] == "교육" and added_type["icon"] == "book-open"
    assert len(added_type["categories"]) == 1

    # 새 유형에 세부분류 추가 & 이름 변경
    r2 = client.post(f"/api/catalog/types/{tcode}/categories", json={"label": "방과후 교재"})
    assert r2.status_code == 201
    t_info = next(t for t in r2.json()["types"] if t["code"] == tcode)
    ccode = next(c["code"] for c in t_info["categories"] if c["label"] == "방과후 교재")
    assert client.patch(f"/api/catalog/types/{tcode}/categories/{ccode}", json={"label": "학습교재"}).status_code == 200
    assert client.patch(f"/api/catalog/types/{tcode}", json={"name": "아동교육지원", "short": "아동교육"}).status_code == 200

    # /api/codes 와 쿨다운 설정·자원 등록에 즉시 반영
    codes = client.get("/api/codes").json()
    assert any(t["code"] == tcode and t["name"] == "아동교육지원" and t["short"] == "아동교육" for t in codes["types"])
    assert any(c["code"] == ccode and c["label"] == "학습교재" for c in codes["categories"][tcode])
    assert client.put("/api/settings", json={"cooldown_by_type": {tcode: 2}}).status_code == 200

    res = client.post("/api/resources", json={"type": tcode, "category": ccode, "description": "문제집 세트", "qty_total": 3})
    assert res.status_code == 201 and res.json()["category_label"] == "학습교재"

    # 사용 중인 유형·세부분류 삭제 거부(409)
    assert client.delete(f"/api/catalog/types/{tcode}/categories/{ccode}").status_code == 409
    assert client.delete(f"/api/catalog/types/{tcode}").status_code == 409

    # 자원 삭제 후 세부분류·유형 삭제 가능 (유형당 최소 1개 세부분류 유지 규칙 포함)
    assert client.delete(f"/api/resources/{res.json()['id']}").status_code == 200
    assert client.delete(f"/api/catalog/types/{tcode}/categories/{ccode}").status_code == 200
    etc_code = added_type["categories"][0]["code"]
    assert client.delete(f"/api/catalog/types/{tcode}/categories/{etc_code}").status_code == 422
    assert client.delete(f"/api/catalog/types/{tcode}").status_code == 200
    assert client.get("/api/settings").json()["cooldown_by_type"].get(tcode) is None


def test_person_birth_date_crud_and_validation(client):
    p = client.post("/api/persons", json={"name": "김복순", "protection_class": "기초수급", "district": "가동", "birth_date": "1948-03-15"})
    assert p.status_code == 201
    data = p.json()
    assert data["birth_date"] == "1948-03-15" and data["birth_year"] == 1948

    # 잘못된 날짜(미래 / 1900년 이전) 거부
    assert client.post("/api/persons", json={"name": "미래인", "birth_date": "2099-01-01"}).status_code == 422
    assert client.post("/api/persons", json={"name": "과거인", "birth_date": "1880-01-01"}).status_code == 422

    # 수정 및 초기화
    p2 = client.patch(f"/api/persons/{data['id']}", json={"birth_date": "1950-12-01"})
    assert p2.status_code == 200 and p2.json()["birth_date"] == "1950-12-01" and p2.json()["birth_year"] == 1950
    p3 = client.patch(f"/api/persons/{data['id']}", json={"birth_date": None})
    assert p3.status_code == 200 and p3.json()["birth_date"] is None and p3.json()["birth_year"] is None

    # 생년월일 정렬
    client.post("/api/persons", json={"name": "어린이", "birth_date": "2018-05-05"})
    client.post("/api/persons", json={"name": "어르신", "birth_date": "1939-01-20"})
    ordered = [x["name"] for x in client.get("/api/persons", params={"sort": "birth_date", "order": "asc"}).json()["items"]]
    assert ordered[:2] == ["어르신", "어린이"]


def test_person_gender_crud_filter_and_validation(client):
    p1 = client.post("/api/persons", json={"name": "김철수", "gender": "남자", "protection_class": "기초수급", "district": "가동"})
    assert p1.status_code == 201 and p1.json()["gender"] == "남"
    p2 = client.post("/api/persons", json={"name": "이영희", "gender": "여", "protection_class": "차상위", "district": "나동"})
    assert p2.status_code == 201 and p2.json()["gender"] == "여"
    assert client.post("/api/persons", json={"name": "오류값", "gender": "기타"}).status_code == 422

    # 수정 및 초기화
    upd = client.patch(f"/api/persons/{p1.json()['id']}", json={"gender": "여성"})
    assert upd.status_code == 200 and upd.json()["gender"] == "여"
    assert client.patch(f"/api/persons/{p1.json()['id']}", json={"gender": "잘못됨"}).status_code == 422
    clr = client.patch(f"/api/persons/{p1.json()['id']}", json={"gender": ""})
    assert clr.status_code == 200 and clr.json()["gender"] == ""

    # 요청 생성 시 신규 대상자 성별 저장 + 필터/정렬 확인
    r = client.post("/api/requests", json={"person": {"name": "박민수", "gender": "남", "district": "가동"}, "type": "MF", "detail": "쌀"})
    assert r.status_code == 201 and r.json()["gender"] == "남"
    assert client.get("/api/persons", params={"gender": "남"}).json()["total"] == 1
    assert client.get("/api/persons", params={"gender": "여"}).json()["total"] == 1


def test_dashboard_drilldown_filters(loaded):
    dash = loaded.get("/api/dashboard").json()
    reqs = loaded.get("/api/requests", params={"status": "open,matched"}).json()
    assert reqs["total"] == dash["counts"]["open_requests"]
    free_res = loaded.get("/api/resources", params={"only_free": True}).json()
    assert free_res["total"] == dash["counts"]["resources_with_stock"]
    conf = loaded.get("/api/allocations", params={"month": dash["month"], "status": "confirmed,delivered"}).json()
    assert conf["total"] == dash["counts"]["confirmed_this_month"]


def test_lists_show_allocation_history(loaded):
    """대상자 목록: 최근 배부·건수 / 자원 목록: 배부완료 수량·받은 사람 수 / 배부 내역: 자원별 조회."""
    allocs = loaded.get("/api/allocations", params={"status": "confirmed,delivered", "size": 500}).json()["items"]
    a = next(x for x in allocs if x["resource_id"])
    mine = [x for x in allocs if x["person_id"] == a["person_id"]]
    persons = loaded.get("/api/persons", params={"members": "all", "size": 500}).json()["items"]
    p = next(x for x in persons if x["id"] == a["person_id"])
    assert p["allocation_count"] == len(mine)
    assert p["last_allocation"]["date"] == max(x["date"] for x in mine)
    assert all("last_allocation" in x and "allocation_count" in x for x in persons)

    by_res = loaded.get("/api/allocations", params={"resource_id": a["resource_id"], "status": "confirmed,delivered"}).json()
    assert by_res["total"] >= 1 and all(x["resource_id"] == a["resource_id"] for x in by_res["items"])
    res = next(r for r in loaded.get("/api/resources", params={"size": 500}).json()["items"] if r["id"] == a["resource_id"])
    delivered = sum(x["qty"] for x in by_res["items"] if x["status"] == "delivered")
    assert res["qty_delivered"] == delivered and res["recipients"] == len({x["person_id"] for x in by_res["items"]})
    assert "donated_at" in res
    assert loaded.get("/api/resources", params={"sort": "donated_at", "order": "desc"}).status_code == 200


def test_persons_sort_by_last_allocation(loaded):
    """'배부 내역' 열 정렬: 최근 배부일 순, 배부가 없는 사람은 방향과 무관하게 뒤."""
    for order in ("asc", "desc"):
        items = loaded.get("/api/persons", params={"sort": "last_allocation", "order": order, "size": 500}).json()["items"]
        dates = [p["last_allocation"]["date"] if p["last_allocation"] else None for p in items]
        have = [x for x in dates if x]
        assert have and have == sorted(have, reverse=order == "desc")
        assert dates == have + [None] * (len(dates) - len(have))


def test_dashboard_stale_stock(client):
    """들어온 지 stale_stock_days 이상 남은 자원만 경고하고, 다 나간 자원은 빼다."""
    from datetime import timedelta
    from app import config
    old = (config.today() - timedelta(days=10)).isoformat()
    new = config.today().isoformat()
    a = client.post("/api/resources", json={"type": "MF", "description": "오래된 쌀", "qty_total": 3, "donated_at": old}).json()
    client.post("/api/resources", json={"type": "MF", "description": "새 쌀", "qty_total": 3, "donated_at": new})
    client.post("/api/resources", json={"type": "MF", "description": "빈 상자", "qty_total": 0, "donated_at": old})
    dash = client.get("/api/dashboard").json()
    assert [r["id"] for r in dash["stale"]] == [a["id"]] and dash["stale_count"] == 1
    assert dash["stale"][0]["held_days"] >= 10 and dash["stale_days"] == 7
    assert any("남아 있는 자원 1건" in line for line in dash["briefing"]["lines"])
    client.put("/api/settings", json={"stale_stock_days": 30})
    assert client.get("/api/dashboard").json()["stale_count"] == 0


def test_person_summary_and_intake_match_preview(client):
    # 대상자·자원 준비
    p = client.post("/api/persons", json={
        "name": "이영희", "protection_class": "기초수급", "district": "중앙동",
        "birth_date": "1945-05-10", "phone": "010-1234-5678", "household_note": "독거 어르신",
    }).json()
    # 전화번호·행정동으로도 검색 가능
    assert client.get("/api/persons", params={"q": "5678"}).json()["total"] == 1
    assert client.get("/api/persons", params={"q": "중앙동"}).json()["total"] == 1

    r_rice = client.post("/api/resources", json={
        "donor": {"name": "중앙마트", "addr": "중앙동 10번지"},
        "type": "MF", "category": "MF_RICE", "description": "백미 10kg", "unit_price": 30000, "qty_total": 5,
    }).json()
    r_fuel = client.post("/api/resources", json={
        "donor": {"name": "에너지후원", "addr": "외곽동 1번지"},
        "type": "HS", "category": "HS_FUEL", "description": "난방유 쿠폰", "unit_price": 100000, "qty_total": 3,
    }).json()

    # 1) 등록 전 신규 대상자 + 복합 욕구 미리보기: DB를 바꾸지 않고 두 유형 모두 적격으로 산출
    pv = client.post("/api/match/preview", json={
        "protection_class": "기초수급", "district": "중앙동",
        "type": "MF", "category": "MF_RICE", "detail": "보일러 고장 및 쌀 부족",
        "ai_needs": [
            {"type": "MF", "category": "MF_RICE", "item": "쌀"},
            {"type": "HS", "category": "HS_FUEL", "item": "난방비"},
        ],
        "ai_urgency": 5, "ai_tags": ["독거", "고령"],
    }).json()
    assert pv["summary"]["eligible"] == 2 and set(pv["matched_types"]) == {"MF", "HS"}
    assert pv["items"][0]["resource"]["id"] == r_rice["id"]      # 같은 동네(중앙동)라 근접성 우위
    assert client.get("/api/requests").json()["total"] == 0      # DB 변경 없음

    # 2) ai_preview 포함 요청 등록 + 신규 대상자 birth_year 자동 채움 확인
    created = client.post("/api/requests", json={
        "person": {"name": "박철수", "protection_class": "차상위", "district": "중앙동", "birth_date": "1950-01-15"},
        "type": "MF", "category": "MF_RICE", "detail": "쌀과 난방비 필요",
        "ai_preview": {
            "source": "fallback",
            "needs": [
                {"type": "MF", "category": "MF_RICE", "item": "쌀"},
                {"type": "HS", "category": "HS_FUEL", "item": "난방비"},
            ],
            "urgency": 4, "tags": ["독거"], "summary": "쌀·난방비 긴급 지원 필요", "confidence": 0.85,
        },
    })
    assert created.status_code == 201
    req = created.json()
    assert req["ai_urgency"] == 4 and len(req["ai_needs"]) == 2
    # 기존 요청 ID 기준 미리보기에서도 두 유형 모두 적격
    pv_req = client.post("/api/match/preview", json={"request_id": req["id"]}).json()
    assert pv_req["summary"]["eligible"] == 2

    # 3) 기존 대상자(이영희) 요청 등록 → 쌀 배부 확정 후 요약(summary)에서 쿨다운·월건수·이력 확인
    req_p = client.post("/api/requests", json={"person_id": p["id"], "type": "MF", "category": "MF_RICE", "detail": "쌀 필요"}).json()
    d = client.post("/api/allocations/drafts", json={"request_id": req_p["id"], "resource_id": r_rice["id"]}).json()
    client.post("/api/allocations/commit", json={"draft_ids": [d["id"]]})

    summary = client.get(f"/api/persons/{p['id']}/summary").json()
    assert summary["person"]["name"] == "이영희"
    assert summary["month_count"] == 1
    assert any(c["type"] == "MF" for c in summary["cooldowns"])
    assert summary["stats_12m"]["count"] == 1 and summary["stats_12m"]["amount"] == 30000
    assert len(summary["recent_allocations"]) == 1
    assert client.get("/api/persons/999999/summary").status_code == 404

    # 쿨다운 중인 대상자(이영희)에 대해 MF 미리보기 시 COOLDOWN 위반 감지
    pv_cd = client.post("/api/match/preview", json={"person_id": p["id"], "type": "MF", "category": "MF_RICE"}).json()
    rice_item = next(x for x in pv_cd["items"] if x["resource"]["id"] == r_rice["id"])
    assert not rice_item["eligible"] and rice_item["overridable"]
    assert any(v["code"] == "COOLDOWN" for v in rice_item["violations"])

    # 4) 대상자·유형 미지정 시 'browse' 모드: 모든 가용 유형을 TYPE_MISMATCH 없이 반환, 유통기한 임박 → 잔여 수량 많은 순 정렬
    r_exp = client.post("/api/resources", json={
        "donor": {"name": "빵집", "addr": "중앙동 5번지"},
        "type": "MF", "category": "MF_GROCERY", "description": "유통임박 식료품", "unit_price": 10000, "qty_total": 2,
        "expires_at": "2026-11-25",
    }).json()
    pv_browse = client.post("/api/match/preview", json={}).json()
    assert pv_browse["mode"] == "browse"
    assert pv_browse["summary"]["eligible"] == 3  # MF 2건 + HS 1건 모두 TYPE_MISMATCH 없이 가용
    assert pv_browse["items"][0]["resource"]["id"] == r_exp["id"]  # 유통기한 임박 최우선
    assert pv_browse["items"][1]["resource"]["id"] == r_rice["id"]  # 그 다음 잔여 수량 많은 순(4 > 3)


def test_request_status_readonly_and_close_reopen(client):
    p = client.post("/api/persons", json={"name": "최민수", "protection_class": "기초수급", "district": "중앙동"}).json()
    res_rice = client.post("/api/resources", json={
        "type": "MF", "category": "MF_RICE", "description": "쌀 10kg", "unit_price": 30000, "qty_total": 3,
    }).json()
    # 복합 요청(MF + HS) 생성
    req = client.post("/api/requests", json={
        "person_id": p["id"], "type": "MF", "category": "MF_RICE", "detail": "쌀과 난방비 필요",
        "ai_preview": {
            "source": "fallback",
            "needs": [
                {"type": "MF", "category": "MF_RICE", "item": "쌀"},
                {"type": "HS", "category": "HS_FUEL", "item": "난방비"},
            ],
            "urgency": 4, "tags": [], "summary": "", "confidence": 0.9,
        },
    }).json()
    assert req["status"] == "open"

    # PATCH로 status 직접 수정 불가
    assert client.patch(f"/api/requests/{req['id']}", json={"status": "fulfilled"}).status_code == 422

    # 초안이 있는 상태에서 종결하면 초안은 자동 해제되고 closed 로 전환
    draft = client.post("/api/allocations/drafts", json={"request_id": req["id"], "resource_id": res_rice["id"]}).json()
    closed = client.post(f"/api/requests/{req['id']}/close")
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    assert client.get("/api/board").json()["drafts"] == []
    # 이미 종결된 요청은 재종결 불가
    assert client.post(f"/api/requests/{req['id']}/close").status_code == 409

    # 다시 열기: 확정 배부가 없으므로 open 으로 복구
    reopened = client.post(f"/api/requests/{req['id']}/reopen")
    assert reopened.status_code == 200 and reopened.json()["status"] == "open"
    assert client.post(f"/api/requests/{req['id']}/reopen").status_code == 409

    # 일부 배부 확정(MF만) → matched(일부 해결) → 종결 → 다시 열기 시 matched 로 복구
    d2 = client.post("/api/allocations/drafts", json={"request_id": req["id"], "resource_id": res_rice["id"]}).json()
    client.post("/api/allocations/commit", json={"draft_ids": [d2["id"]]})
    partial = next(x for x in client.get("/api/requests").json()["items"] if x["id"] == req["id"])
    assert partial["status"] == "matched"

    assert client.post(f"/api/requests/{req['id']}/close").json()["status"] == "closed"
    assert client.post(f"/api/requests/{req['id']}/reopen").json()["status"] == "matched"

    # 단일 유형 요청 해결 후에는 종결 불가
    req_single = client.post("/api/requests", json={"person_id": p["id"], "type": "MF", "detail": "쌀"}).json()
    d3 = client.post("/api/allocations/drafts", json={
        "request_id": req_single["id"], "resource_id": res_rice["id"], "rule_override_note": "예외",
    }).json()
    client.post("/api/allocations/commit", json={"draft_ids": [d3["id"]]})
    assert client.post(f"/api/requests/{req_single['id']}/close").status_code == 409
