"""암호 로그인: 최초 설정, 해시 저장, 보호되는 API, 잠금, 세션 만료, 암호 변경·초기화."""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.models import AuthCredential, AuthSession
from app.db.session import init_db, make_engine
from app.main import create_app
from app.services import auth

PW = "Sharing-2026!"


@pytest.fixture()
def env():
    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False)
    with TestClient(app) as c:
        yield c, sf, app
    e.dispose()


def test_api_is_closed_until_password_is_set(env):
    c, _, _ = env
    st = c.get("/api/auth/status").json()
    assert st["configured"] is False and st["authenticated"] is False and st["setup_allowed"] is True
    for url in ("/api/persons", "/api/board", "/api/io/export?kind=all", "/api/backup", "/api/events"):
        r = c.get(url)
        assert r.status_code == 401 and r.json()["code"] == "AUTH_REQUIRED", url
    assert c.get("/api/health").status_code == 200
    assert "openapi" not in c.get("/openapi.json").text


def test_setup_stores_only_a_hash_and_logs_in(env):
    c, sf, _ = env
    r = c.post("/api/auth/setup", json={"password": PW})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert c.get("/api/persons").status_code == 200
    with sf() as s:
        cred = s.get(AuthCredential, 1)
        assert cred.password_hash.startswith("scrypt$") and PW not in cred.password_hash
        token = c.cookies["happiness_session"]
        assert token not in [x.token_hash for x in s.scalars(select(AuthSession))]
    assert c.post("/api/auth/setup", json={"password": "Another-pass1"}).status_code == 409


@pytest.mark.parametrize("bad", ["short1!", "aaaaaaaaaaaa", "abcdefghijkl", "a1a1a1a1a1a1"])
def test_weak_passwords_are_rejected(env, bad):
    assert env[0].post("/api/auth/setup", json={"password": bad}).status_code == 422


def test_setup_only_from_this_pc(env):
    _, _, app = env
    with TestClient(app, client=("192.168.0.9", 5000)) as other:
        assert other.get("/api/auth/status").json()["setup_allowed"] is False
        assert other.post("/api/auth/setup", json={"password": PW}).status_code == 403
    with TestClient(app, base_url="http://evil.example") as rebound:     # DNS 리바인딩
        assert rebound.post("/api/auth/setup", json={"password": PW}).status_code == 403


def test_repeated_failures_lock_even_the_right_password(env):
    c, _, _ = env
    c.post("/api/auth/setup", json={"password": PW})
    c.post("/api/auth/logout")
    codes = [c.post("/api/auth/login", json={"password": "wrong-pass-1"}).status_code for _ in range(5)]
    assert codes == [401] * 5
    r = c.post("/api/auth/login", json={"password": PW})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_logout_and_expiry_end_the_session(env):
    c, sf, _ = env
    c.post("/api/auth/setup", json={"password": PW})
    token = c.cookies["happiness_session"]
    c.post("/api/auth/logout")
    c.cookies.set("happiness_session", token)
    assert c.get("/api/persons").status_code == 401                     # 로그아웃한 토큰은 다시 못 쓴다
    c.cookies.clear()
    c.post("/api/auth/login", json={"password": PW})
    with sf() as s:
        row = s.scalars(select(AuthSession)).one()
        row.last_seen -= auth.IDLE + timedelta(seconds=1)
        s.commit()
    assert c.get("/api/persons").status_code == 401


def test_change_password_revokes_other_sessions(env):
    c, _, app = env
    c.post("/api/auth/setup", json={"password": PW})
    with TestClient(app) as second:
        assert second.post("/api/auth/login", json={"password": PW}).status_code == 200
        bad = c.post("/api/auth/password", json={"current": "wrong-pass-1", "new": "New-pass-2026"})
        assert bad.status_code == 422
        assert c.post("/api/auth/password", json={"current": PW, "new": "New-pass-2026"}).status_code == 200
        assert c.get("/api/persons").status_code == 200
        assert second.get("/api/persons").status_code == 401
        assert second.post("/api/auth/login", json={"password": PW}).status_code == 401


def test_cross_origin_writes_are_refused(env):
    c, _, _ = env
    c.post("/api/auth/setup", json={"password": PW})
    r = c.post("/api/auth/logout", headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert c.get("/api/persons").status_code == 200


def test_reset_returns_to_first_run(env):
    c, sf, _ = env
    c.post("/api/auth/setup", json={"password": PW})
    with sf() as s:
        auth.reset(s)
    st = c.get("/api/auth/status").json()
    assert st["configured"] is False and st["authenticated"] is False
