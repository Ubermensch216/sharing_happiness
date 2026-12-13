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
    assert client.get("/api/codes").json()["protection_classes"] == ["기초수급", "차상위", "일반"]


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
