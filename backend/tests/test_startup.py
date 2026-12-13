"""start.bat 실행 시 '빈 화면 / 페이지를 찾을 수 없음' 을 막는 회귀 테스트."""
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import cli
from app.db.session import init_db, make_engine
from app.main import create_app


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Handler(BaseHTTPRequestHandler):
    body = json.dumps({"ok": True, "version": "1.0.0"}).encode()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *a):  # noqa: D401
        pass


def serve_in_thread(port: int, handler=_Handler) -> HTTPServer:
    srv = HTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ---------------- 브라우저는 서버가 준비된 뒤에만 열린다 ----------------
def test_browser_opens_only_after_server_is_ready():
    port = free_port()
    opened: list[tuple[str, float]] = []
    t0 = time.monotonic()
    th = cli.open_browser_when_ready(port, timeout=10, opener=lambda url: opened.append((url, time.monotonic() - t0)))
    time.sleep(1.0)
    assert opened == [], "서버가 아직 없는데 브라우저를 열었다 → '연결할 수 없음' 화면의 원인"
    srv = serve_in_thread(port)
    try:
        th.join(timeout=5)
        assert len(opened) == 1 and opened[0][0] == f"http://127.0.0.1:{port}"
        assert opened[0][1] >= 1.0                       # 서버가 뜬 뒤에 열림
    finally:
        srv.shutdown()


def test_browser_not_opened_if_server_never_comes_up():
    port = free_port()
    opened = []
    th = cli.open_browser_when_ready(port, timeout=1.0, opener=opened.append)
    th.join(timeout=4)
    assert opened == [] and not th.is_alive()            # 영원히 대기하지 않고 포기


def test_port_in_use_and_service_detection():
    port = free_port()
    assert not cli.port_in_use(port) and not cli.is_happiness_service(port)
    srv = serve_in_thread(port)
    try:
        assert cli.port_in_use(port) and cli.is_happiness_service(port)
    finally:
        srv.shutdown()
        srv.server_close()


def test_other_program_on_port_is_not_mistaken_for_our_service():
    class Other(_Handler):
        body = b"<html>hello</html>"
    port = free_port()
    srv = serve_in_thread(port, Other)
    try:
        assert cli.port_in_use(port) and not cli.is_happiness_service(port)
    finally:
        srv.shutdown()
        srv.server_close()


def test_serve_reports_already_running_and_does_not_start_second_server(capsys):
    port = free_port()
    srv = serve_in_thread(port)
    try:
        assert cli.main(["serve", "--port", str(port)]) == 0          # 새 서버를 띄우지 않고 정상 종료
        assert "이미 실행 중" in capsys.readouterr().out
    finally:
        srv.shutdown()
        srv.server_close()


def test_serve_refuses_when_other_program_holds_the_port(capsys):
    class Other(_Handler):
        body = b"nope"
    port = free_port()
    srv = serve_in_thread(port, Other)
    try:
        assert cli.main(["serve", "--port", str(port)]) == 2
        assert "다른 프로그램" in capsys.readouterr().out
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------- 화면 파일 서빙 ----------------
@pytest.fixture()
def sf():
    e = make_engine(":memory:")
    init_db(e)
    yield sessionmaker(bind=e, expire_on_commit=False)
    e.dispose()


def make_dist(tmp_path):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text('<!doctype html><script src="/assets/app-abc123.js"></script><div id="root"></div>', encoding="utf-8")
    (d / "assets" / "app-abc123.js").write_text("console.log(1)", encoding="utf-8")
    return d


def test_index_is_revalidated_and_hashed_assets_are_immutable(sf, tmp_path):
    """옛 index.html 이 캐시되면 다시 빌드한 뒤 사라진 assets 를 찾느라 빈 화면이 된다."""
    with TestClient(create_app(session_factory=sf, start_ai=False, frontend_dist=make_dist(tmp_path), require_auth=False)) as c:
        for path in ("/", "/manage", "/anything/deep"):
            r = c.get(path)
            assert r.status_code == 200 and 'id="root"' in r.text
            assert r.headers["cache-control"] == "no-cache", path
        a = c.get("/assets/app-abc123.js")
        assert a.status_code == 200 and "immutable" in a.headers["cache-control"]
        assert c.get("/assets/gone-deadbeef.js").status_code == 404          # 없는 자원은 404(HTML 로 위장하지 않음)
        assert c.get("/api/nope").status_code == 404 and c.get("/api/health").json()["ok"]


def test_missing_frontend_shows_helpful_page_not_json_404(sf, tmp_path):
    with TestClient(create_app(session_factory=sf, start_ai=False, frontend_dist=tmp_path / "empty")) as c:
        r = c.get("/")
        assert r.status_code == 503 and "text/html" in r.headers["content-type"]
        assert "화면 파일" in r.text and "setup.bat" in r.text
        assert c.get("/api/health").json()["ok"]                              # API 는 정상
