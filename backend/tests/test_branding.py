from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.session import init_db, make_engine
from app.main import create_app

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture()
def client():
    e = make_engine(":memory:")
    init_db(e)
    app = create_app(session_factory=sessionmaker(bind=e, expire_on_commit=False), start_ai=False, require_auth=False)
    with TestClient(app) as c:
        yield c
    e.dispose()


def _upload(c, data: bytes, name="logo.png"):
    return c.post("/api/branding/logo", files={"file": (name, data, "application/octet-stream")})


def test_default_is_empty(client):
    assert client.get("/api/branding").json() == {"org_name": "", "logo_url": None}
    assert client.get("/api/branding/logo").status_code == 404


def test_org_name_roundtrip_and_validation(client):
    assert client.put("/api/branding", json={"org_name": "  연산6동 \n 주민센터 "}).json()["org_name"] == "연산6동 주민센터"
    assert client.get("/api/branding").json()["org_name"] == "연산6동 주민센터"
    assert client.put("/api/branding", json={"org_name": "가" * 31}).status_code == 422
    assert client.put("/api/branding", json={"org_name": 5}).status_code == 422
    assert client.put("/api/branding", json={"org_name": ""}).json()["org_name"] == ""    # 비우면 표시 안 함


def test_logo_upload_serve_replace_delete(client):
    r = _upload(client, PNG)
    assert r.status_code == 200
    url = r.json()["logo_url"]
    assert url.endswith("?v=1")
    got = client.get(url)
    assert got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert _upload(client, b"GIF89a" + b"\x00" * 16).json()["logo_url"].endswith("?v=2")    # 교체하면 주소가 바뀐다
    assert client.delete("/api/branding/logo").json()["logo_url"] is None
    assert client.get("/api/branding/logo").status_code == 404
    assert client.delete("/api/branding/logo").status_code == 200                           # 이미 없어도 안전


def test_logo_rejects_non_images_and_oversize(client):
    assert _upload(client, b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "x.svg").status_code == 415
    assert _upload(client, b"MZ\x90\x00 not an image", "evil.png").status_code == 415      # 확장자가 아니라 내용으로 판별
    assert _upload(client, PNG + b"\x00" * (512 * 1024)).status_code == 413
    assert client.get("/api/branding").json()["logo_url"] is None


def test_branding_not_leaked_into_settings_or_audit_payload(client):
    _upload(client, PNG)
    assert "logo" not in client.get("/api/settings").json()
    entries = client.get("/api/audit", params={"action": "branding"}).json()["items"]
    assert entries and all("b64" not in str(e["after"]) and "b64" not in str(e["before"]) for e in entries)
