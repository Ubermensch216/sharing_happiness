"""GitHub 저장소(origin/main)를 기준으로 한 프로그램 업데이트.

- 확인: 공개 저장소(config.UPDATE_REPO)의 main 을 로그인 없이 받아 와 지금 커밋과 비교한다.
  git 의 remote 설정(SSH 주소 등)이나 저장된 GitHub 로그인에 기대지 않는다.
- 적용: fast-forward 로만 받는다. 화면(frontend/dist)은 저장소에 없으므로 화면 소스가 바뀌면 여기서 다시 빌드하고,
  빌드까지 성공해야 끝난다. 중간에 실패하면 코드를 이전 커밋으로 되돌린다.
- 재실행 판단: 바뀐 파일 경로로 정한다. 적용 뒤의 '재실행 필요'는 서버가 켜질 때의 커밋과 지금 커밋을 비교하므로
  화면을 새로고침해도 남고, 재실행하면 저절로 사라진다.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterable
from pathlib import Path

from .. import config
from . import backup

log = logging.getLogger("happiness")

REMOTE = "origin"
BRANCH = "main"
UPSTREAM = f"refs/remotes/{REMOTE}/{BRANCH}"

GIT_TIMEOUT = 60
FETCH_TIMEOUT = 90
NPM_TIMEOUT = 600

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class UpdateError(Exception):
    """화면에 그대로 보여 줄 수 있는 업데이트 오류."""


# ---------------- 영향 판단 ----------------
def classify(paths: Iterable[str]) -> dict:
    """바뀐 파일들로 업데이트 뒤에 사용자가 할 일을 정한다.
    level: restart(프로그램 재실행) > refresh(브라우저 새로고침) > none(할 일 없음)"""
    backend = deps = frontend = launcher = False
    for p in paths:
        if p == "backend/requirements.txt":
            deps = True
        elif p.startswith("backend/app/"):
            backend = True
        elif p.startswith("frontend/"):
            if not p.endswith((".test.ts", ".test.tsx")):
                frontend = True
        elif p.startswith("scripts/") and p.endswith(".ps1") or "/" not in p and p.endswith(".bat"):
            launcher = True
    reasons: list[str] = []
    if backend:
        reasons.append("서버 프로그램이 바뀌어, 다시 켜야 새 코드가 동작합니다.")
    if deps:
        reasons.append("필요한 패키지 목록이 바뀌어, 다시 켤 때 자동으로 설치됩니다. (인터넷 연결 필요, 몇 분 걸릴 수 있음)")
    if frontend:
        reasons.append("화면이 바뀌어, 업데이트 중에 화면을 다시 만듭니다.")
    if launcher:
        reasons.append("설치·실행 스크립트가 바뀌었습니다. 다음에 프로그램을 켤 때부터 적용됩니다.")
    if backend or deps:
        level = "restart"
    elif frontend:
        level = "refresh"
    else:
        level = "none"
        if not reasons:
            reasons.append("문서 등 실행과 무관한 파일만 바뀌었습니다.")
    return {"level": level, "reasons": reasons, "build": frontend}


# ---------------- 화면 빌드 ----------------
def find_npm(root: Path) -> str | None:
    portable = root / "tools" / "node" / "npm.cmd"
    if portable.exists():
        return str(portable)
    return shutil.which("npm.cmd") or shutil.which("npm")


def build_frontend(root: Path, install: bool) -> Path:
    """화면을 var/update_dist 에 빌드하고 그 경로를 돌려준다. 쓰고 있는 frontend/dist 는 건드리지 않는다."""
    npm = find_npm(root)
    if npm is None:
        raise UpdateError("화면을 다시 만드는 데 필요한 Node.js 를 찾을 수 없습니다.")
    front = root / "frontend"
    out = root / "var" / "update_dist"
    shutil.rmtree(out, ignore_errors=True)
    env = {**os.environ, "npm_config_fund": "false", "npm_config_audit": "false", "npm_config_update_notifier": "false"}
    env["PATH"] = f"{Path(npm).parent}{os.pathsep}{env.get('PATH', '')}"   # 휴대용 Node.js 일 때 node 를 찾도록
    steps = []
    if install or not (front / "node_modules").exists():
        steps.append([npm, "ci"])
    steps.append([npm, "run", "build", "--", "--outDir", str(out), "--emptyOutDir"])
    for cmd in steps:
        try:
            r = subprocess.run(cmd, cwd=front, env=env, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=NPM_TIMEOUT, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise UpdateError(f"화면을 만들지 못했습니다: {e}") from e
        if r.returncode != 0:
            tail = (r.stderr.strip() or r.stdout.strip())[-600:]
            raise UpdateError(f"화면을 만들지 못했습니다.\n{tail}")
    if not (out / "index.html").exists():
        raise UpdateError("화면을 만들었지만 결과 파일이 없습니다.")
    return out


def install_dist(built: Path, dist: Path) -> None:
    """새 화면 파일을 dist 에 넣는다. index.html 을 마지막에 바꿔, 도중에도 깨진 화면이 나가지 않게 한다.
    (폴더째 바꾸면 서버가 열고 있는 assets 때문에 Windows 에서 실패할 수 있다)"""
    dist.mkdir(parents=True, exist_ok=True)
    fresh = {p.relative_to(built) for p in built.rglob("*") if p.is_file()}
    index = Path("index.html")
    for rel in sorted(fresh - {index}):
        (dist / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built / rel, dist / rel)
    tmp = dist / "index.html.new"
    shutil.copy2(built / index, tmp)
    os.replace(tmp, dist / index)
    for p in list(dist.rglob("*")):
        if p.is_file() and p.relative_to(dist) not in fresh:
            try:
                p.unlink()
            except OSError:
                log.warning("이전 화면 파일을 지우지 못했습니다: %s", p)
    shutil.rmtree(built, ignore_errors=True)


# ---------------- 업데이트 ----------------
class Updater:
    def __init__(self, root: Path | None = None, dist: Path | None = None, repo_url: str | None = None,
                 builder: Callable[[Path, bool], Path] = build_frontend,
                 make_backup: Callable[[], object] = lambda: backup.make_backup(reason="before-update")):
        self.root = Path(root or config.BASE_DIR)
        self.dist = Path(dist or config.FRONTEND_DIST)
        self.repo_url = repo_url or config.UPDATE_REPO
        self._builder = builder
        self._backup = make_backup
        self._lock = threading.Lock()
        self._job: dict = {"state": "idle", "step": "", "error": "", "result": None}
        self._thread: threading.Thread | None = None
        self.boot_sha = self._head_or_none()     # 지금 돌고 있는 서버 코드의 커밋

    def _git(self, *args: str, timeout: float = GIT_TIMEOUT) -> str:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C"}
        try:
            r = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=self.root, env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        except FileNotFoundError as e:
            raise UpdateError("이 PC 에서 Git 을 찾을 수 없습니다. https://git-scm.com 에서 설치해 주세요.") from e
        except subprocess.TimeoutExpired as e:
            raise UpdateError("응답이 없어 중단했습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.") from e
        if r.returncode != 0:
            raise UpdateError(r.stderr.strip() or r.stdout.strip() or f"git {args[0]} 실패")
        return r.stdout

    def _head_or_none(self) -> str | None:
        if not (self.root / ".git").exists():
            return None
        try:
            return self._git("rev-parse", "HEAD").strip()
        except UpdateError:
            return None

    def _changed(self, a: str, b: str) -> list[str]:
        out = self._git("diff", "--name-only", "--no-renames", "-z", a, b)
        return [p for p in out.split("\0") if p]

    def _commits(self, rev: str, limit: int) -> list[dict]:
        out = self._git("log", f"-{limit}", "--date=short", "--format=%h%x1f%ad%x1f%s", rev)
        return [dict(zip(("sha", "date", "subject"), line.split("\x1f", 2))) for line in out.splitlines() if line]

    def unsupported_reason(self) -> str:
        if shutil.which("git") is None:
            return "이 PC 에 Git 이 설치되어 있지 않아 화면에서 업데이트할 수 없습니다."
        if not (self.root / ".git").exists():
            return "압축 파일로 설치한 프로그램이라 화면에서 업데이트할 수 없습니다. GitHub 저장소를 git clone 으로 받은 설치본에서 쓸 수 있습니다."
        return ""

    def status(self) -> dict:
        """네트워크 없이 알 수 있는 상태: 현재 버전, 재실행 대기 여부, 진행 중인 작업."""
        out = {"supported": True, "reason": self.unsupported_reason(), "current": None,
               "restart_required": False, "job": dict(self._job)}
        if out["reason"]:
            out["supported"] = False
            return out
        try:
            out["current"] = (self._commits("HEAD", 1) or [None])[0]
            head = self._git("rev-parse", "HEAD").strip()
            if self.boot_sha and head != self.boot_sha and self._job["state"] != "running":
                out["restart_required"] = classify(self._changed(self.boot_sha, head))["level"] == "restart"
        except UpdateError as e:
            out["supported"], out["reason"] = False, str(e)
        return out

    def check(self) -> dict:
        reason = self.unsupported_reason()
        if reason:
            raise UpdateError(reason)
        if not self._lock.acquire(blocking=False):
            raise UpdateError("업데이트 작업이 진행 중입니다.")
        try:
            try:
                # 저장된 로그인(자격 증명 관리자)을 쓰지 않아, 로그인 창이 뜨거나 오래된 로그인 때문에 실패하지 않게 한다.
                self._git("-c", "credential.helper=", "fetch", "--quiet", "--no-tags", self.repo_url,
                          f"+refs/heads/{BRANCH}:{UPSTREAM}", timeout=FETCH_TIMEOUT)
            except UpdateError as e:
                raise UpdateError(_explain_fetch_error(str(e))) from e
            head = self._git("rev-parse", "HEAD").strip()
            target = self._git("rev-parse", UPSTREAM).strip()
            ahead, behind = map(int, self._git("rev-list", "--left-right", "--count", f"{head}...{target}").split())
            out = {"available": behind > 0, "behind": behind, "target": target, "commits": [],
                   "impact": None, "blockers": []}
            if behind == 0:
                return out
            out["commits"] = self._commits(f"{head}..{target}", 30)
            out["impact"] = classify(self._changed(head, target))
            out["blockers"] = self._blockers(ahead, out["impact"])
            return out
        finally:
            self._lock.release()

    def _blockers(self, ahead: int, impact: dict) -> list[str]:
        out = []
        branch = self._git("rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch != BRANCH:
            out.append(f"지금 '{branch}' 브랜치에 있습니다. {BRANCH} 브랜치에서만 업데이트할 수 있습니다.")
        if ahead:
            out.append(f"GitHub 에 올리지 않은 커밋이 {ahead}개 있습니다. 먼저 올리거나 정리해 주세요.")
        dirty = [line[3:] for line in self._git("status", "--porcelain", "--untracked-files=no").splitlines() if line]
        if dirty:
            more = f" 외 {len(dirty) - 3}개" if len(dirty) > 3 else ""
            out.append(f"이 PC 에서 직접 고친 파일이 있습니다 ({', '.join(dirty[:3])}{more}). 커밋하거나 되돌린 뒤 다시 확인해 주세요.")
        if impact["build"] and self._builder is build_frontend and find_npm(self.root) is None:
            out.append("화면을 다시 만드는 데 필요한 Node.js 가 없습니다. setup.bat -Rebuild 를 한 번 실행한 뒤 다시 시도해 주세요.")
        return out

    def start(self, target: str) -> None:
        """target(확인 때 받은 커밋)까지의 업데이트를 백그라운드에서 시작한다."""
        reason = self.unsupported_reason()
        if reason:
            raise UpdateError(reason)
        if not self._lock.acquire(blocking=False):
            raise UpdateError("업데이트 작업이 이미 진행 중입니다.")
        try:
            head = self._git("rev-parse", "HEAD").strip()
            if target != self._git("rev-parse", UPSTREAM).strip() or target == head:
                raise UpdateError("확인한 뒤에 상태가 바뀌었습니다. 업데이트를 다시 확인해 주세요.")
            ahead = int(self._git("rev-list", "--count", f"{target}..{head}").strip())
            changed = self._changed(head, target)
            impact = classify(changed)
            blockers = self._blockers(ahead, impact)
            if blockers:
                raise UpdateError(" ".join(blockers))
            self._job = {"state": "running", "step": "준비 중", "error": "", "result": None}
            self._thread = threading.Thread(target=self._run, args=(head, target, changed, impact), name="self-update")
            self._thread.start()
        except BaseException:
            self._lock.release()
            raise

    def wait(self, timeout: float = 30) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _run(self, head: str, target: str, changed: list[str], impact: dict) -> None:
        merged = False
        try:
            self._job["step"] = "데이터를 백업하는 중"
            self._backup()
            self._job["step"] = "새 버전을 받는 중"
            self._git("merge", "--ff-only", "--quiet", target)
            merged = True
            if impact["build"]:
                self._job["step"] = "화면을 다시 만드는 중 (1~3분)"
                deps = any(p in ("frontend/package.json", "frontend/package-lock.json") for p in changed)
                install_dist(self._builder(self.root, deps), self.dist)
            self._job = {"state": "done", "step": "", "error": "", "result": impact}
        except Exception as e:  # noqa: BLE001 - 어떤 실패든 화면에 알려야 한다
            log.exception("self-update failed")
            msg = str(e) if isinstance(e, UpdateError) else f"{type(e).__name__}: {e}"
            if merged:
                try:
                    self._git("reset", "--keep", head)
                    msg += "\n이전 버전으로 되돌렸습니다. 지금 쓰던 그대로 사용할 수 있습니다."
                except UpdateError as re:
                    msg += f"\n이전 버전으로 되돌리지 못했습니다: {re}"
            self._job = {"state": "failed", "step": "", "error": msg, "result": None}
        finally:
            self._lock.release()


def _explain_fetch_error(msg: str) -> str:
    low = msg.lower()
    if any(k in low for k in ("authentication", "could not read username", "terminal prompts disabled", "repository not found", "403", "404")):
        return "업데이트 저장소를 찾을 수 없습니다. 저장소가 비공개로 바뀌었거나 주소가 바뀌었을 수 있으니 관리자에게 문의해 주세요."
    if any(k in low for k in ("could not resolve host", "unable to access", "failed to connect", "timed out")):
        return "GitHub 에 연결하지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요."
    return f"업데이트를 확인하지 못했습니다: {msg}"
