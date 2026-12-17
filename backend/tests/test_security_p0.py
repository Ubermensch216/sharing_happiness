"""P0 보안·정합성·카탈로그·동시성 정비 회귀 테스트."""
from __future__ import annotations

import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

import app.config as cfg
from app.ai import assist, enrich, fallback_rules, schemas
from app.db.crypto import is_encrypted, rrn_hash
from app.db.models import Allocation, AuditLog, AuthCredential, AuthUser, ExplanationCache, Person, Request, Resource
from app.db.session import SCHEMA_VERSION, init_db, make_engine
from app.io import excel_export, excel_import
from app.main import create_app
from app.matching.context import MatchContext
from app.matching.optimizer import Pair, solve_flow
from app.services import allocation as alloc_svc
from app.services import auth as auth_svc
from app.services import backup, catalog, settings as settings_svc
from tests import factories as f
from tests.test_ai import FakeClient

ADMIN_PW = "Admin-Pass-2026!"
STAFF_PW = "Staff-Pass-2026!"
VIEWER_PW = "Viewer-Pass-2026!"


@pytest.fixture()
def auth_env():
    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False, require_auth=True)
    with TestClient(app) as c:
        yield c, sf, app
    e.dispose()


@pytest.fixture()
def client():
    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False, require_auth=False)
    with TestClient(app) as c:
        c.sf = sf
        yield c
    e.dispose()


def test_rrn_is_encrypted_at_rest_and_migrated_from_v8(tmp_path):
    """DB 파일에 주민번호 평문이 저장되지 않고, v8 평문 DB 도 v9 마이그레이션 시 자동 암호화된다."""
    db_path = tmp_path / "rrn_enc.db"
    e1 = make_engine(db_path)
    init_db(e1)
    e1.dispose()

    # v8 평문 주민번호 + 레거시 AuthCredential 상태 흉내
    con = sqlite3.connect(db_path)
    con.executescript(
        "INSERT INTO person (name, protection_class, district, household_note, phone, history_only, rrn, head_rrn, relation_to_head)"
        " VALUES ('평문가장','기초수급','가동','','',0,'800101-1234567','800101-1234567','본인');"
        f"INSERT INTO auth_credential (id, password_hash) VALUES (1, '{auth_svc.hash_password(ADMIN_PW)}');"
        "UPDATE setting SET value='8' WHERE key='schema_version';"
    )
    con.commit()
    con.close()

    e2 = make_engine(db_path)
    init_db(e2)
    with e2.connect() as c:
        raw_rrn, raw_head, rh, hh = c.execute(
            text("SELECT rrn, head_rrn, rrn_hash, head_rrn_hash FROM person WHERE name='평문가장'")
        ).one()
        assert is_encrypted(raw_rrn) and "800101" not in raw_rrn and "1234567" not in raw_rrn
        assert is_encrypted(raw_head) and "1234567" not in raw_head
        assert rh == rrn_hash("800101-1234567") and hh == rh
        assert c.execute(text("SELECT value FROM setting WHERE key='schema_version'")).scalar() in (SCHEMA_VERSION, str(SCHEMA_VERSION))
        assert c.execute(text("SELECT username, role FROM auth_user")).all() == [("admin", "admin")]

    # ORM 조회는 평문으로 투명하게 복호화된다
    sf = sessionmaker(bind=e2, expire_on_commit=False)
    with sf() as s:
        p = s.scalar(select(Person).where(Person.rrn_hash == rrn_hash("800101-1234567")))
        assert p is not None and p.rrn == "800101-1234567" and p.head_rrn == "800101-1234567"
    e2.dispose()


def test_rbac_roles_and_actor_audit_and_dev_origin_blocked(auth_env):
    """관리자·담당자·조회자 권한 분리, 감사로그 작성자 기록, 운영 모드 5173 Origin 차단을 검증한다."""
    c, sf, app = auth_env
    assert c.post("/api/auth/setup", json={"password": ADMIN_PW}).status_code == 200
    assert c.get("/api/auth/status").json()["multi_user"] is False

    # 운영 모드(DEV_MODE=False)에서는 Vite 5173 오리진의 쓰기 요청이 차단된다
    r_cors = c.post("/api/persons", json={"name": "외부시도"}, headers={"Origin": "http://localhost:5173"})
    assert r_cors.status_code == 403

    # 관리자: 담당자·조회자 계정 생성
    r_staff = c.post("/api/auth/users", json={"username": "kim", "display_name": "김담당", "role": "staff", "password": STAFF_PW})
    assert r_staff.status_code == 201
    r_viewer = c.post("/api/auth/users", json={"username": "lee", "display_name": "이조회", "role": "viewer", "password": VIEWER_PW})
    assert r_viewer.status_code == 201
    assert c.get("/api/auth/status").json()["multi_user"] is True

    # 마지막 활성 관리자 강등/비활성화/자신 삭제 차단
    admin_id = c.get("/api/auth/status").json()["user"]["id"]
    assert c.patch(f"/api/auth/users/{admin_id}", json={"role": "staff"}).status_code == 409
    assert c.patch(f"/api/auth/users/{admin_id}", json={"active": False}).status_code == 409
    assert c.delete(f"/api/auth/users/{admin_id}").status_code == 409

    # 다중 계정 상태에서는 아이디 없이 로그인 불가
    with TestClient(app) as anon:
        assert anon.post("/api/auth/login", json={"password": ADMIN_PW}).status_code == 422

    # 담당자(staff): 실무 CRUD 가능, 관리자 전용(설정/사용자/백업/카탈로그) 403 차단
    with TestClient(app) as staff:
        assert staff.post("/api/auth/login", json={"username": "kim", "password": STAFF_PW}).status_code == 200
        p = staff.post("/api/persons", json={"name": "민원인"}).json()
        assert p["id"]
        assert staff.put("/api/settings", json={"cooldown_months": 6}).status_code == 403
        assert staff.get("/api/auth/users").status_code == 403
        assert staff.post("/api/backup").status_code == 403
        assert staff.post("/api/catalog/districts", json={"name": "새동"}).status_code == 403
        assert staff.post("/api/auth/logout").status_code == 200

    # 조회자(viewer): 읽기·매칭 미리보기 가능, 쓰기 및 엑셀 내보내기 403 차단
    with TestClient(app) as viewer:
        assert viewer.post("/api/auth/login", json={"username": "lee", "password": VIEWER_PW}).status_code == 200
        assert viewer.get("/api/persons").status_code == 200
        assert viewer.post("/api/match/preview", json={"detail": "쌀"}).status_code == 200
        assert viewer.post("/api/persons", json={"name": "쓰기불가"}).status_code == 403
        assert viewer.get("/api/io/export?kind=all").status_code == 403

    # 감사로그에 작성자 아이디(kim)와 로그아웃 기록이 남는다
    with sf() as s:
        actors = {(a.action, a.actor) for a in s.scalars(select(AuditLog))}
        assert ("person.create", "kim") in actors
        assert ("auth.logout", "kim") in actors


def test_excel_export_sanitizes_formula_injection(session):
    p = f.person(session, name="=CMD|' /C calc'!A0")
    f.request(session, p, "MF", detail="+1+1 위험수식")
    session.commit()
    raw = excel_export.build_workbook(session, ["beneficiaries"])
    wb = openpyxl.load_workbook(BytesIO(raw))
    ws = wb["대상자"]
    row = [ws.cell(2, i).value for i in range(1, ws.max_column + 1)]
    assert row[3].startswith("'=CMD")
    assert row[9].startswith("'+1+1")


async def test_dynamic_catalog_works_across_ai_and_excel(session, monkeypatch):
    """커스텀 유형/세부분류 추가 시 AI 스키마·폴백·보강·엑셀 가져오기가 모두 동적으로 인식한다."""
    monkeypatch.setattr(cfg, "AI_ENABLED", False)
    catalog.type_add(session, "긴급돌봄", short="돌봄", icon="shapes", code="CARE")
    catalog.category_add(session, "CARE", "방문간호", code="CARE_NURSE")
    session.flush()

    tax = catalog.ai_taxonomy(session)
    req_schema = schemas.request_schema(tax)
    assert "CARE" in req_schema["properties"]["needs"]["items"]["properties"]["type"]["enum"]
    assert "CARE_NURSE" in req_schema["properties"]["needs"]["items"]["properties"]["category"]["enum"]

    fb = fallback_rules.classify_request("방문간호 도움이 필요합니다", "CARE", taxonomy=tax)
    assert fb["needs"][0]["type"] == "CARE" and fb["needs"][0]["category"] == "CARE_NURSE"

    p = f.person(session, name="돌봄대상")
    r = f.request(session, p, "CARE", detail="방문간호 요청")
    session.commit()
    await enrich.enrich_request(session, r.id, None)
    session.commit()
    assert r.ai_needs and r.ai_needs[0]["category"] == "CARE_NURSE"

    # 엑셀 자원 가져오기에서도 커스텀 유형 '긴급돌봄' 을 정상 인식
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["기탁자성명", "자원유형", "자원분류", "자원내용", "수량"])
    ws.append(["돌봄기탁자", "긴급돌봄", "CARE_NURSE", "방문간호 쿠폰", 5])
    buf = BytesIO()
    wb.save(buf)
    imp = excel_import.import_file(session, buf.getvalue(), kind="resources")
    assert imp["resources_created"] == 1 and imp["invalid_rows"] == 0


async def test_explanation_cache_invalidates_when_facts_change(session, monkeypatch):
    monkeypatch.setattr(cfg, "AI_ENABLED", True)
    monkeypatch.setattr(cfg, "today", lambda: date(2026, 12, 1))
    p = f.person(session, prot="기초수급")
    req = f.request(session, p, "MF", detail="쌀 필요", requested=date(2026, 11, 21))
    res = f.resource(session, "MF", "MF_RICE", desc="백미 10kg")
    session.commit()

    class StubClient(FakeClient):
        async def chat_text(self, messages, timeout=None):
            return "기초수급 가구로 10일 대기 중이며 백미 지원 적합도가 높습니다."

    txt = await assist.explain_llm(session, req.id, res.id, StubClient())
    session.commit()
    assert txt and "10일" in txt
    assert assist.get_explanation(session, req.id, res.id)["source"] == "llm"

    # 기준일이 5일 지나 대기일수가 15일로 바뀌면 기존 캐시는 자동 무효화되어 재계산 대상(pending=True)이 된다
    monkeypatch.setattr(cfg, "today", lambda: date(2026, 12, 6))
    stale = assist.get_explanation(session, req.id, res.id)
    assert stale["source"] == "rule" and stale["pending"] is True and "15일" in stale["text"]


def test_resource_photo_rejects_non_image_magic_bytes(client, monkeypatch):
    monkeypatch.setattr(cfg, "AI_ENABLED", True)
    svg = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    r = client.post("/api/ai/parse/resource-photo", files={"file": ("x.svg", svg, "image/svg+xml")})
    assert r.status_code == 415


def test_backup_honors_db_backup_keep_setting(tmp_path):
    db_path = tmp_path / "b.db"
    bdir = tmp_path / "backups"
    e = make_engine(db_path)
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    with sf() as s:
        settings_svc.update_settings(s, {"backup_keep": 2})
        s.commit()
    e.dispose()

    for i in range(4):
        backup.make_backup(db_path=db_path, reason=f"r{i}", backup_dir=bdir)
    assert len(list(bdir.glob("happiness_*.db"))) == 2


def test_resource_patch_validation_and_audit_logs(client):
    p = client.post("/api/persons", json={"name": "감사대상"}).json()
    res = client.post("/api/resources", json={"type": "MF", "description": "백미", "qty_total": 3, "unit_price": 10000}).json()
    req = client.post("/api/requests", json={"person_id": p["id"], "type": "MF", "detail": "쌀"}).json()

    # PATCH 검증 오류는 500 대신 422 반환
    assert client.patch(f"/api/resources/{res['id']}", json={"unit_price": -100}).status_code == 422
    assert client.patch(f"/api/resources/{res['id']}", json={"qty_total": "abc"}).status_code == 422
    assert client.patch(f"/api/resources/{res['id']}", json={"expires_at": "not-a-date"}).status_code == 422

    # 정상 PATCH + deliver 감사로그(before/after) 확인
    assert client.patch(f"/api/resources/{res['id']}", json={"unit_price": 20000}).status_code == 200
    assert client.patch(f"/api/persons/{p['id']}", json={"district": "서동"}).status_code == 200
    bc = client.post("/api/allocations/batch-confirm", json={
        "request_id": req["id"],
        "items": [{"resource_id": res["id"], "qty": 1, "expected_version": res["version"] + 1}],
    })
    assert bc.status_code == 200, bc.text
    alloc_id = bc.json()["confirmed"][0]
    assert client.post(f"/api/allocations/{alloc_id}/deliver").status_code == 200

    with client.sf() as s:
        ru = s.scalars(select(AuditLog).where(AuditLog.action == "resource.update")).first()
        pu = s.scalars(select(AuditLog).where(AuditLog.action == "person.update")).first()
        dl = s.scalars(select(AuditLog).where(AuditLog.action == "allocation.deliver")).first()
        assert ru is not None and ru.before == {"unit_price": 10000} and ru.after == {"unit_price": 20000}
        assert pu is not None and pu.before["district"] == "" and pu.after["district"] == "서동"
        assert dl is not None and dl.before == {"status": "confirmed"} and dl.after == {"status": "delivered"}


def test_batch_confirm_is_atomic_all_or_nothing(client):
    """다중 자원 일괄 확정 중 2번째 자원이 충돌하면 1번째 자원도 롤백되어 부분 확정이 남지 않는다."""
    p = client.post("/api/persons", json={"name": "원자테스트"}).json()
    r1 = client.post("/api/resources", json={"type": "MF", "description": "백미", "qty_total": 2}).json()
    r2 = client.post("/api/resources", json={"type": "HS", "description": "연탄", "qty_total": 1}).json()
    req = client.post("/api/requests", json={"person_id": p["id"], "type": "MF", "detail": "쌀과 연탄"}).json()

    # r2 는 유형 불일치(OVERRIDE_REQUIRED) 이므로 전체 409 롤백되어야 한다
    fail = client.post("/api/allocations/batch-confirm", json={
        "request_id": req["id"],
        "items": [
            {"resource_id": r1["id"], "qty": 1, "expected_version": r1["version"]},
            {"resource_id": r2["id"], "qty": 1, "expected_version": r2["version"]},
        ],
    })
    assert fail.status_code == 409 and fail.json()["code"] == "OVERRIDE_REQUIRED"
    with client.sf() as s:
        assert s.query(Allocation).count() == 0
        assert s.get(Resource, r1["id"]).qty_allocated == 0

    # 예외 사유를 넣으면 2건 모두 한 번에 확정
    ok = client.post("/api/allocations/batch-confirm", json={
        "request_id": req["id"],
        "items": [
            {"resource_id": r1["id"], "qty": 1, "expected_version": r1["version"]},
            {"resource_id": r2["id"], "qty": 1, "expected_version": r2["version"]},
        ],
        "rule_override_note": "겨울철 복합 지원",
    })
    assert ok.status_code == 200 and len(ok.json()["confirmed"]) == 2


def test_concurrent_file_db_commits_cannot_overallocate(tmp_path):
    """재고 1개 자원에 대해 두 스레드가 동시에 batch_confirm 해도 최대 1건만 확정된다."""
    e = make_engine(tmp_path / "race.db")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    with sf() as s:
        p1, p2 = f.person(s, name="경합1"), f.person(s, name="경합2")
        q1, q2 = f.request(s, p1, "MF"), f.request(s, p2, "MF")
        res = f.resource(s, "MF", "MF_RICE", qty=1)
        s.commit()
        qid1, qid2, rid = q1.id, q2.id, res.id

    def run_confirm(qid: int) -> int:
        with sf() as s:
            try:
                allocs = alloc_svc.batch_confirm(s, qid, [{"resource_id": rid, "qty": 1}])
                s.commit()
                return len(allocs)
            except alloc_svc.AllocationError:
                s.rollback()
                return 0

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(run_confirm, qid1)
        f2 = pool.submit(run_confirm, qid2)
        r1, r2 = f1.result(), f2.result()

    assert r1 + r2 == 1
    with sf() as s:
        assert s.get(Resource, rid).qty_allocated == 1
    e.dispose()


def test_optimizer_never_assigns_same_multitype_request_twice(session):
    """복합 욕구 요청(MF+HS)이 있는 경우 solve_flow 가 동일 request_id 에 2회 배정하지 않고 남은 자원을 타인에게 재배정한다."""
    p1 = f.person(session, name="복합대상", prot="기초수급")
    p2 = f.person(session, name="주거대기", prot="일반")
    q1 = f.request(session, p1, "MF", detail="쌀과 연탄")
    q1.ai_needs = [{"type": "MF", "category": "MF_RICE", "item": "쌀"}, {"type": "HS", "category": "HS_FUEL", "item": "연탄"}]
    q2 = f.request(session, p2, "HS", detail="연탄")
    r_mf = f.resource(session, "MF", "MF_RICE", qty=1)
    r_hs = f.resource(session, "HS", "HS_FUEL", qty=1)
    session.flush()

    ctx = MatchContext.build(session, with_vectors=False)
    pairs = [
        Pair(q1.id, p1.id, r_mf.id, "MF", 95.0),
        Pair(q1.id, p1.id, r_hs.id, "HS", 90.0),
        Pair(q2.id, p2.id, r_hs.id, "HS", 70.0),
    ]
    chosen = solve_flow(ctx, pairs)
    req_ids = [p.request_id for p in chosen]
    assert len(req_ids) == len(set(req_ids))             # 동일 요청 중복 배정 금지
    assert {(p.request_id, p.resource_id) for p in chosen} == {(q1.id, r_mf.id), (q2.id, r_hs.id)}
