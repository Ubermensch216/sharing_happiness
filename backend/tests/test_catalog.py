from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.session import init_db, make_engine
from app.main import create_app


@pytest.fixture()
def client():
    e = make_engine(":memory:")
    init_db(e)
    app = create_app(session_factory=sessionmaker(bind=e, expire_on_commit=False), start_ai=False, require_auth=False)
    with TestClient(app) as c:
        yield c
    e.dispose()


def _names(out, key):
    return [x["name"] for x in out[key]]


def test_defaults(client):
    out = client.get("/api/catalog").json()
    assert _names(out, "protection_classes") == ["기초수급", "차상위", "일반"]
    assert out["districts"] == []
    assert [g["group"] for g in out["qualifications"]] == ["수급자", "차상위"]
    assert [x["name"] for x in out["qualifications"][0]["items"]] == ["기초생계급여", "기초의료급여", "기초주거급여", "기초교육급여"]
    assert len(out["qualifications"][1]["items"]) == 6
    assert len(out["disability_types"]) == 15
    assert [x["name"] for x in out["disability_grades"]] == ["심한장애", "심하지 않은 장애"]
    codes = client.get("/api/codes").json()
    assert codes["protection_classes"] == ["기초수급", "차상위", "일반"]
    assert codes["qualifications"]["수급자"] == ["기초생계급여", "기초의료급여", "기초주거급여", "기초교육급여"]
    assert len(codes["disability_types"]) == 15
    assert codes["disability_grades"] == ["심한장애", "심하지 않은 장애"]


def test_district_crud_and_rename_cascade(client):
    assert client.post("/api/catalog/districts", json={"name": "연산1동"}).status_code == 201
    assert client.post("/api/catalog/districts", json={"name": "연산1동"}).status_code == 409
    assert client.post("/api/catalog/districts", json={"name": "  "}).status_code == 422
    client.post("/api/catalog/districts", json={"name": "연산2동"})
    client.put("/api/settings", json={"district_adjacency": [["연산1동", "연산2동"]]})
    pid = client.post("/api/persons", json={"name": "홍길동", "district": "연산1동"}).json()["id"]

    # 쓰이는 값은 삭제 불가, 이름 변경은 대상자·인접표까지 따라간다
    assert client.delete("/api/catalog/districts/연산1동").status_code == 409
    out = client.patch("/api/catalog/districts/연산1동", json={"name": "연산6동"}).json()
    assert _names(out, "districts") == ["연산6동", "연산2동"]
    assert client.get("/api/persons").json()["items"][0]["district"] == "연산6동"
    assert client.get("/api/settings").json()["district_adjacency"] == [["연산6동", "연산2동"]]

    # 쓰이지 않는 값은 삭제되고 인접표에서도 빠진다
    out = client.delete("/api/catalog/districts/연산2동").json()
    assert _names(out, "districts") == ["연산6동"]
    assert client.get("/api/settings").json()["district_adjacency"] == []
    assert pid


def test_data_only_values_are_listed(client):
    client.post("/api/persons", json={"name": "김", "district": "미등록동"})
    assert "미등록동" in client.get("/api/codes").json()["districts"]


def test_protection_crud(client):
    assert client.post("/api/catalog/protection", json={"name": "긴급지원", "weight": 0.8}).status_code == 201
    assert client.post("/api/catalog/protection", json={"name": "긴급지원"}).status_code == 409
    assert client.post("/api/catalog/protection", json={"name": "범위밖", "weight": 1.5}).status_code == 422
    # 새 구분으로 대상자 등록 가능, 기존에 없던 값은 거부
    assert client.post("/api/persons", json={"name": "김", "protection_class": "긴급지원"}).status_code == 201
    assert client.post("/api/persons", json={"name": "이", "protection_class": "없는구분"}).status_code == 422
    assert client.delete("/api/catalog/protection/긴급지원").status_code == 409

    out = client.patch("/api/catalog/protection/긴급지원", json={"name": "위기가구", "weight": 0.9}).json()
    row = next(x for x in out["protection_classes"] if x["name"] == "위기가구")
    assert row["weight"] == 0.9 and row["count"] == 1
    assert client.get("/api/persons").json()["items"][0]["protection_class"] == "위기가구"
    assert client.delete("/api/catalog/protection/일반").status_code == 200
    assert "일반" not in client.get("/api/codes").json()["protection_classes"]


def test_cannot_delete_last_protection(client):
    for n in ("기초수급", "차상위"):
        assert client.delete(f"/api/catalog/protection/{n}").status_code == 200
    assert client.delete("/api/catalog/protection/일반").status_code == 422


def test_protection_weight_feeds_vulnerability(client):
    """보호구분 취약도 점수를 바꾸면 점수 계산(취약도)에 반영된다."""
    from app.matching.context import MatchContext
    from app.matching.scoring import request_factors

    client.patch("/api/catalog/protection/일반", json={"weight": 1.0})
    pid = client.post("/api/persons", json={"name": "김", "protection_class": "일반"}).json()["id"]
    rid = client.post("/api/requests", json={"person_id": pid, "type": "MF"}).json()["id"]
    sf = client.app.state.session_factory
    with sf() as s:
        ctx = MatchContext.build(s, with_vectors=False)
        assert request_factors(ctx, ctx.requests[rid]).vulnerability == 1.0


def test_qualification_crud_cascade_and_excel(client):
    from io import BytesIO
    import openpyxl

    # 추가·중복(공백 무시)·구분자 금지·존재하지 않는 그룹 검증
    assert client.post("/api/catalog/qualifications/없는그룹", json={"name": "테스트"}).status_code == 404
    assert client.post("/api/catalog/qualifications/차상위", json={"name": "한부모가족"}).status_code == 201
    assert client.post("/api/catalog/qualifications/차상위", json={"name": "한부모 가족"}).status_code == 409
    assert client.post("/api/catalog/qualifications/차상위", json={"name": "가족,추가"}).status_code == 422

    # 새로 추가한 자격명으로 대상자 등록 시 자격분류·보호구분 자동 결정
    p = client.post("/api/persons", json={"name": "이한별", "qualifications": ["한부모가족"]})
    assert p.status_code == 201, p.text
    pj = p.json()
    assert pj["qualification_class"] == "차상위" and pj["protection_class"] == "차상위"

    # 사용 중인 자격명은 삭제 불가
    assert client.delete("/api/catalog/qualifications/차상위/한부모가족").status_code == 409

    # 이름 변경 시 대상자의 qualifications / qualification 도 함께 갱신
    renamed = client.patch("/api/catalog/qualifications/차상위/한부모가족", json={"name": "청년차상위"}).json()
    sub = next(g["items"] for g in renamed["qualifications"] if g["group"] == "차상위")
    item = next(x for x in sub if x["name"] == "청년차상위")
    assert item["count"] == 1
    got = client.get("/api/persons").json()["items"][0]
    assert got["qualifications"] == ["청년차상위"] and got["qualification"] == "청년차상위"

    # 엑셀 명부 업로드 시 동적 자격명을 경고 없이 인식
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["가구원성명", "가구원주민등록번호", "자격명"])
    ws.append(["김명부", "850101-2123456", "청년차상위"])
    buf = BytesIO()
    wb.save(buf)
    imp = client.post("/api/io/import", files={"file": ("roster.xlsx", buf.getvalue(), "application/octet-stream")})
    assert imp.status_code == 200, imp.text
    ij = imp.json()
    assert ij["added"] == 1 and ij["warnings"] == []

    # 미사용 자격명(조손가족) 삭제 가능 및 /api/codes 반영
    assert client.delete("/api/catalog/qualifications/차상위/조손가족").status_code == 200
    assert "조손가족" not in client.get("/api/codes").json()["qualifications"]["차상위"]


def test_disability_type_and_grade_crud_and_cascade(client):
    # 장애유형 CRUD + 대상자 연동
    assert client.post("/api/catalog/disability-types", json={"name": "희귀난치성장애"}).status_code == 201
    assert client.post("/api/catalog/disability-types", json={"name": "희귀 난치성 장애"}).status_code == 409
    assert client.post("/api/catalog/disability-grades", json={"name": "미등록"}).status_code == 201
    assert client.post("/api/catalog/disability-grades", json={"name": "심한 장애"}).status_code == 409

    p = client.post("/api/persons", json={
        "name": "박희망", "disability_type": "희귀난치성장애", "disability_grade": "미등록",
    })
    assert p.status_code == 201, p.text

    # 사용 중인 항목은 삭제 불가
    assert client.delete("/api/catalog/disability-types/희귀난치성장애").status_code == 409
    assert client.delete("/api/catalog/disability-grades/미등록").status_code == 409

    # 이름 변경 시 대상자 값까지 함께 변경
    t_out = client.patch("/api/catalog/disability-types/희귀난치성장애", json={"name": "희귀질환장애"}).json()
    assert next(x for x in t_out["disability_types"] if x["name"] == "희귀질환장애")["count"] == 1
    g_out = client.patch("/api/catalog/disability-grades/미등록", json={"name": "판정대기"}).json()
    assert next(x for x in g_out["disability_grades"] if x["name"] == "판정대기")["count"] == 1

    person = client.get("/api/persons").json()["items"][0]
    assert person["disability_type"] == "희귀질환장애" and person["disability_grade"] == "판정대기"
    codes = client.get("/api/codes").json()
    assert "희귀질환장애" in codes["disability_types"] and "판정대기" in codes["disability_grades"]

    # 미사용 항목 삭제
    assert client.delete("/api/catalog/disability-types/간장애").status_code == 200
    assert "간장애" not in client.get("/api/codes").json()["disability_types"]
    client.patch(f"/api/persons/{person['id']}", json={"disability_grade": "심한장애"})
    assert client.delete("/api/catalog/disability-grades/판정대기").status_code == 200
