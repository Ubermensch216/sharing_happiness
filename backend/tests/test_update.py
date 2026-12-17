"""GitHub 업데이트: 영향 판단, 실제 git 저장소(로컬 bare 원격)로 확인·적용·되돌리기, API 권한."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services.update import UpdateError, Updater, classify


@pytest.mark.parametrize("paths,level,build", [
    (["backend/app/main.py"], "restart", False),
    (["backend/requirements.txt"], "restart", False),
    (["frontend/src/App.tsx", "backend/app/api/system.py"], "restart", True),
    (["frontend/src/App.tsx"], "refresh", True),
    (["frontend/package-lock.json"], "refresh", True),
    (["frontend/src/history.test.ts"], "none", False),
    (["README.md", "docs/USER_GUIDE.md", "backend/tests/test_api.py"], "none", False),
    (["start.bat", "scripts/start.ps1"], "none", False),
])
def test_classify(paths, level, build):
    out = classify(paths)
    assert (out["level"], out["build"]) == (level, build)
    assert out["reasons"] or level == "none"


def test_classify_launcher_is_announced():
    assert "다음에 프로그램을 켤 때" in classify(["start.bat"])["reasons"][0]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def commit(repo: Path, path: str, content: str, msg: str) -> str:
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8")
    git(repo, "add", path)
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def repos(tmp_path: Path):
    """(개발자 저장소, 설치본). 개발자가 push 하면 설치본이 업데이트를 볼 수 있다."""
    remote, dev, app = tmp_path / "remote.git", tmp_path / "dev", tmp_path / "app"
    remote.mkdir(); dev.mkdir()
    git(remote, "init", "-q", "--bare", "-b", "main")
    git(dev, "init", "-q", "-b", "main")
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        git(dev, "config", k, v)
    (dev / ".gitignore").write_text("frontend/dist/\nvar/\n", encoding="utf-8")
    git(dev, "add", ".gitignore")
    commit(dev, "backend/app/main.py", "v1", "첫 버전")
    git(dev, "remote", "add", "origin", str(remote))
    git(dev, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", "-c", "core.autocrlf=false", str(remote), str(app))
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        git(app, "config", k, v)
    return dev, app


def publish(dev: Path, path: str, content: str, msg: str) -> str:
    sha = commit(dev, path, content, msg)
    git(dev, "push", "-q", "origin", "main")
    return sha


def fake_build(text: str):
    def build(root: Path, install: bool) -> Path:
        out = root / "var" / "update_dist"
        (out / "assets").mkdir(parents=True, exist_ok=True)
        (out / "index.html").write_text(text, encoding="utf-8")
        (out / "assets" / "new.js").write_text("new", encoding="utf-8")
        return out
    return build


def no_build(root: Path, install: bool) -> Path:
    raise AssertionError("빌드하면 안 되는 업데이트")


def make(app: Path, builder=no_build, backups: list | None = None, repo_url: str | None = None) -> Updater:
    log = backups if backups is not None else []
    return Updater(root=app, dist=app / "frontend" / "dist", builder=builder, make_backup=lambda: log.append(1),
                   repo_url=repo_url or git(app, "remote", "get-url", "origin"))


def test_up_to_date(repos):
    _, app = repos
    out = make(app).check()
    assert out["available"] is False and out["behind"] == 0


def test_backend_update_requires_restart_until_restarted(repos):
    dev, app = repos
    backups: list = []
    u = make(app, backups=backups)
    target = publish(dev, "backend/app/main.py", "v2", "서버 개선")
    found = u.check()
    assert found["available"] and found["target"] == target and not found["blockers"]
    assert found["impact"]["level"] == "restart"
    assert [c["subject"] for c in found["commits"]] == ["서버 개선"]
    u.start(target); u.wait()
    assert u.status()["job"]["state"] == "done"
    assert (app / "backend/app/main.py").read_text() == "v2"
    assert backups == [1]
    assert u.status()["restart_required"] is True
    assert make(app).status()["restart_required"] is False      # 재실행(새 Updater) 뒤에는 사라진다


def test_frontend_update_builds_and_needs_only_refresh(repos):
    dev, app = repos
    dist = app / "frontend" / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("old", encoding="utf-8")
    (dist / "assets" / "old.js").write_text("old", encoding="utf-8")
    u = make(app, builder=fake_build("new"))
    target = publish(dev, "frontend/src/App.tsx", "x", "화면 개선")
    assert u.check()["impact"]["level"] == "refresh"
    u.start(target); u.wait()
    st = u.status()
    assert st["job"]["state"] == "done" and st["job"]["result"]["level"] == "refresh"
    assert st["restart_required"] is False
    assert (dist / "index.html").read_text(encoding="utf-8") == "new"
    assert (dist / "assets" / "new.js").exists() and not (dist / "assets" / "old.js").exists()


def test_build_failure_rolls_back(repos):
    dev, app = repos
    before = git(app, "rev-parse", "HEAD")

    def broken(root: Path, install: bool) -> Path:
        raise UpdateError("화면을 만들지 못했습니다.")

    u = make(app, builder=broken)
    target = publish(dev, "frontend/src/App.tsx", "x", "깨진 화면")
    u.check(); u.start(target); u.wait()
    job = u.status()["job"]
    assert job["state"] == "failed" and "되돌렸습니다" in job["error"]
    assert git(app, "rev-parse", "HEAD") == before
    assert not (app / "frontend/src/App.tsx").exists()


def test_backup_failure_stops_before_touching_code(repos):
    dev, app = repos
    before = git(app, "rev-parse", "HEAD")

    def fail():
        raise OSError("디스크 꽉 참")

    u = Updater(root=app, builder=no_build, make_backup=fail, repo_url=git(app, "remote", "get-url", "origin"))
    target = publish(dev, "backend/app/main.py", "v2", "서버 개선")
    u.check(); u.start(target); u.wait()
    assert u.status()["job"]["state"] == "failed"
    assert git(app, "rev-parse", "HEAD") == before


def test_local_edits_block_update(repos):
    dev, app = repos
    target = publish(dev, "backend/app/main.py", "v2", "서버 개선")
    (app / "backend/app/main.py").write_text("내가 고침", encoding="utf-8")
    u = make(app)
    assert any("직접 고친 파일" in b for b in u.check()["blockers"])
    with pytest.raises(UpdateError):
        u.start(target)
    assert (app / "backend/app/main.py").read_text(encoding="utf-8") == "내가 고침"


def test_unpushed_commits_block_update(repos):
    dev, app = repos
    publish(dev, "backend/app/main.py", "v2", "서버 개선")
    commit(app, "local.txt", "x", "이 PC 만의 커밋")
    assert any("올리지 않은 커밋" in b for b in make(app).check()["blockers"])


def test_other_branch_blocks_update(repos):
    dev, app = repos
    publish(dev, "backend/app/main.py", "v2", "서버 개선")
    git(app, "switch", "-q", "-c", "feature/x")
    assert any("main 브랜치에서만" in b for b in make(app).check()["blockers"])


def test_stale_target_is_rejected_and_lock_released(repos):
    dev, app = repos
    u = make(app)
    publish(dev, "backend/app/main.py", "v2", "서버 개선")
    u.check()
    with pytest.raises(UpdateError, match="다시 확인"):
        u.start("0" * 40)
    assert u.check()["available"]


def test_unreachable_remote_is_explained(repos):
    _, app = repos
    with pytest.raises(UpdateError, match="확인하지 못했습니다|찾을 수 없습니다|연결하지 못했습니다"):
        make(app, repo_url=str(app / "no-such-repo")).check()


def test_ignores_origin_remote_setting(repos):
    """origin 이 SSH 주소이거나 없어도, 정해진 공개 저장소에서 받는다."""
    dev, app = repos
    url = git(app, "remote", "get-url", "origin")
    git(app, "remote", "set-url", "origin", "git@github.com:nobody/none.git")
    publish(dev, "backend/app/main.py", "v2", "서버 개선")
    assert make(app, repo_url=url).check()["available"]


def test_default_repo_is_public_https():
    from app import config
    assert config.UPDATE_REPO.startswith("https://github.com/")


def test_not_a_git_install(tmp_path: Path):
    st = make(tmp_path, repo_url="unused").status()
    assert st["supported"] is False and "압축 파일" in st["reason"]


# ---------------- API ----------------
class StubUpdater:
    def __init__(self):
        self.started: list[str] = []

    def status(self):
        return {"supported": True}

    def check(self):
        return {"available": False}

    def start(self, target: str):
        self.started.append(target)


@pytest.fixture()
def api_app(tmp_path: Path):
    from sqlalchemy.orm import sessionmaker

    from app.db.session import init_db, make_engine
    from app.main import create_app
    e = make_engine(str(tmp_path / "t.db"))
    init_db(e)
    app = create_app(sessionmaker(bind=e, expire_on_commit=False), start_ai=False, require_auth=False)
    app.state.updater = StubUpdater()
    yield app
    e.dispose()


def test_api_local_can_check_and_apply(api_app):
    c = TestClient(api_app)
    assert c.get("/api/update/status").json() == {"supported": True, "local": True}
    assert c.post("/api/update/check").json() == {"available": False}
    assert c.post("/api/update/apply", json={"target": "a" * 40}).status_code == 202
    assert api_app.state.updater.started == ["a" * 40]


def test_api_rejects_non_sha_target(api_app):
    assert TestClient(api_app).post("/api/update/apply", json={"target": "--upload-pack=x"}).status_code == 422


def test_api_lan_client_cannot_check_or_apply(api_app):
    c = TestClient(api_app, client=("192.168.0.20", 50000))
    assert c.get("/api/update/status").json()["local"] is False
    assert c.post("/api/update/check").status_code == 403
    assert c.post("/api/update/apply", json={"target": "a" * 40}).status_code == 403
    assert api_app.state.updater.started == []


def test_api_requires_login(api_app):
    api_app.state.require_auth = True
    c = TestClient(api_app)
    assert c.get("/api/update/status").status_code == 401
    assert c.post("/api/update/apply", json={"target": "a" * 40}).status_code == 401
