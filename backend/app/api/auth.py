"""로그인·로그아웃·암호 설정·RBAC 사용자 관리 API 와 /api 보안 미들웨어."""
from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import config
from ..services import audit
from ..services import auth as svc
from .deps import actor, get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE = "happiness_session"
PUBLIC_PATHS = {"/api/health"}
BACKGROUND_PATHS = {"/api/ai/status", "/api/events"}     # 화면이 주기적으로 부르는 것: 세션을 연장하지 않는다
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}
# 조회자(viewer)도 사용할 수 있는 읽기 전용 POST 시뮬레이션 경로
VIEWER_SAFE_POSTS = {"/api/match/preview", "/api/match/candidates"}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
                               "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
}


def _client(request: HttpRequest) -> str:
    return request.client.host if request.client else "local"


def is_local(request: HttpRequest) -> bool:
    """이 PC 에서 localhost 주소로 연 요청인가. Host 까지 보는 것은 외부 사이트가 자기 도메인을
    127.0.0.1 로 돌려(DNS 리바인딩) 최초 암호를 가로채지 못하게 하기 위해서다."""
    return (_client(request) in LOCAL_HOSTS | {"testclient"}
            and (request.url.hostname or "") in LOCAL_HOSTS | {"testserver"})


def _same_origin(request: HttpRequest) -> bool:
    """다른 사이트가 로그인된 브라우저로 변경 요청을 보내는 것(CSRF)을 막는다."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    if config.DEV_MODE and origin in DEV_ORIGINS:
        return True
    return urlsplit(origin).netloc == request.headers.get("host")


def _is_admin_only(method: str, path: str) -> bool:
    if path.startswith("/api/auth/users") or path.startswith("/api/update"):
        return True
    if path == "/api/settings" and method != "GET":
        return True
    if path.startswith("/api/catalog") and method != "GET":
        return True
    if path.startswith("/api/branding") and method != "GET":
        return True
    if path in ("/api/backup", "/api/ai/reanalyze") and method == "POST":
        return True
    return False


def _role_allowed(role: str, method: str, path: str) -> tuple[bool, str]:
    if role == "admin":
        return True, ""
    if _is_admin_only(method, path):
        return False, "관리자 권한이 필요합니다"
    if role == "viewer":
        if path == "/api/io/export":
            return False, "조회 전용 계정은 전체 데이터를 내보낼 수 없습니다"
        if method not in ("GET", "HEAD", "OPTIONS") and path not in VIEWER_SAFE_POSTS:
            return False, "조회 전용 계정은 변경 작업을 수행할 수 없습니다"
    return True, ""


async def guard(request: HttpRequest, call_next):
    path = request.url.path
    is_api = path == "/api" or path.startswith("/api/")
    response = None
    request.state.user = None
    if is_api and request.method not in ("GET", "HEAD", "OPTIONS") and not _same_origin(request):
        response = JSONResponse({"detail": "허용되지 않은 출처의 요청입니다"}, status_code=403)
    elif (is_api and request.app.state.require_auth and request.method != "OPTIONS"
          and path not in PUBLIC_PATHS and not (path.startswith("/api/auth/") and not path.startswith("/api/auth/users"))):
        def check():
            with request.app.state.session_factory() as s:
                return svc.check_session_user(s, request.cookies.get(COOKIE), touch=path not in BACKGROUND_PATHS)

        user = await run_in_threadpool(check)
        if user is None:
            response = JSONResponse({"detail": "로그인이 필요합니다", "code": "AUTH_REQUIRED"}, status_code=401)
        else:
            request.state.user = user
            ok, msg = _role_allowed(user.role, request.method, path)
            if not ok:
                response = JSONResponse({"detail": msg, "code": "FORBIDDEN"}, status_code=403)
    if response is None:
        response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if is_api and path != "/api/events":
        response.headers["Cache-Control"] = "no-store"
    return response


def _set_cookie(request: HttpRequest, response: Response, token: str) -> None:
    # 만료 시각을 주지 않아 브라우저를 닫으면 사라진다. HTTPS(직접/프록시) 접속이면 Secure 도 붙는다.
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=is_https, path="/")


def _fail(e: svc.AuthError) -> HTTPException:
    headers = {"Retry-After": str(e.retry_after)} if e.retry_after else None
    return HTTPException(e.status, e.message, headers=headers)


class SetupIn(BaseModel):
    password: str = Field(max_length=1024)
    username: str = Field(default="admin", max_length=40)
    display_name: str = Field(default="관리자", max_length=60)


class LoginIn(BaseModel):
    password: str = Field(max_length=1024)
    username: str = Field(default="", max_length=40)


class ChangeIn(BaseModel):
    current: str = Field(max_length=1024)
    new: str = Field(max_length=1024)


class UserCreateIn(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    display_name: str = Field(default="", max_length=60)
    role: str = Field(default="staff")
    password: str = Field(max_length=1024)


class UserPatchIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=60)
    role: str | None = None
    active: bool | None = None
    password: str | None = Field(default=None, max_length=1024)


@router.get("/status")
def status(request: HttpRequest, db: Session = Depends(get_db)):
    required = request.app.state.require_auth
    user = svc.check_session_user(db, request.cookies.get(COOKIE), touch=False) if required else None
    return {
        "configured": svc.is_configured(db),
        "authenticated": (not required) or (user is not None),
        "multi_user": svc.is_multi_user(db),
        "user": svc.user_out(user) if user else ({"id": 0, "username": "local", "display_name": "관리자", "role": "admin", "active": True} if not required else None),
        "setup_allowed": is_local(request),
        "min_length": svc.MIN_LENGTH,
    }


@router.post("/setup")
def setup(body: SetupIn, request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    if not is_local(request):
        raise HTTPException(403, "최초 암호는 서버가 설치된 PC에서 http://127.0.0.1 주소로 접속해 정해야 합니다")
    try:
        user = svc.setup(db, body.password, body.username, body.display_name)
        token, user = svc.login(db, body.password, _client(request), username=user.username)
    except svc.AuthError as e:
        raise _fail(e) from e
    request.state.user = user
    audit.log(db, "auth.setup", "auth", user.id, after={"username": user.username, "role": user.role}, actor=actor(request))
    db.commit()
    _set_cookie(request, response, token)
    return {"ok": True, "user": svc.user_out(user)}


@router.post("/login")
def login(body: LoginIn, request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    try:
        token, user = svc.login(db, body.password, _client(request), username=body.username)
    except svc.AuthError as e:
        audit.log(db, "auth.login_failed", "auth", None, after={"username": body.username or ""}, actor=actor(request))
        db.commit()
        raise _fail(e) from e
    request.state.user = user
    audit.log(db, "auth.login", "auth", user.id, after={"username": user.username, "role": user.role}, actor=actor(request))
    db.commit()
    _set_cookie(request, response, token)
    return {"ok": True, "user": svc.user_out(user)}


@router.post("/logout")
def logout(request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE)
    user = svc.check_session_user(db, token, touch=False)
    if user is not None:
        request.state.user = user
    svc.logout(db, token)
    audit.log(db, "auth.logout", "auth", user.id if user else None, actor=actor(request))
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/password")
def change_password(body: ChangeIn, request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    user = svc.check_session_user(db, request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "로그인이 필요합니다")
    request.state.user = user
    try:
        token = svc.change_password(db, body.current, body.new, _client(request), user_id=user.id)
    except svc.AuthError as e:
        # 현재 암호가 틀린 것은 로그인이 풀린 것이 아니므로 401 대신 422
        raise _fail(svc.AuthError(e.message, 422 if e.status == 401 else e.status, e.retry_after)) from e
    audit.log(db, "auth.password_change", "auth", user.id, actor=actor(request))
    db.commit()
    _set_cookie(request, response, token)
    return {"ok": True}


# ---------------- 사용자 관리 (admin 전용 — guard 에서 역할 검사) ----------------
@router.get("/users")
def users_list(db: Session = Depends(get_db)):
    return {"items": svc.list_users(db), "roles": list(svc.ROLES)}


@router.post("/users", status_code=201)
def users_create(body: UserCreateIn, request: HttpRequest, db: Session = Depends(get_db)):
    try:
        u = svc.create_user(db, body.username, body.display_name, body.role, body.password)
    except svc.AuthError as e:
        raise _fail(e) from e
    audit.log(db, "auth.user_create", "auth_user", u.id, after={"username": u.username, "role": u.role}, actor=actor(request))
    db.commit()
    return svc.user_out(u)


@router.patch("/users/{uid}")
def users_update(uid: int, body: UserPatchIn, request: HttpRequest, db: Session = Depends(get_db)):
    try:
        u = svc.update_user(db, uid, display_name=body.display_name, role=body.role, active=body.active, password=body.password)
    except svc.AuthError as e:
        raise _fail(e) from e
    audit.log(db, "auth.user_update", "auth_user", u.id,
              after={"role": u.role, "active": u.active, "password_reset": bool(body.password)}, actor=actor(request))
    db.commit()
    return svc.user_out(u)


@router.delete("/users/{uid}")
def users_delete(uid: int, request: HttpRequest, db: Session = Depends(get_db)):
    cur = getattr(request.state, "user", None)
    try:
        u = svc.delete_user(db, uid, current_user_id=cur.id if cur else None)
    except svc.AuthError as e:
        raise _fail(e) from e
    audit.log(db, "auth.user_delete", "auth_user", uid, before={"username": u.username, "role": u.role}, actor=actor(request))
    db.commit()
    return {"ok": True}
