"""로그인·로그아웃·암호 설정 API 와, 그 밖의 /api 를 지키는 미들웨어."""
from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..services import audit
from ..services import auth as svc
from .deps import actor, get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE = "happiness_session"
PUBLIC_PATHS = {"/api/health"}
BACKGROUND_PATHS = {"/api/ai/status", "/api/events"}     # 화면이 주기적으로 부르는 것: 세션을 연장하지 않는다
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}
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
    if not origin or origin in DEV_ORIGINS:
        return True
    return urlsplit(origin).netloc == request.headers.get("host")


async def guard(request: HttpRequest, call_next):
    path = request.url.path
    is_api = path == "/api" or path.startswith("/api/")
    response = None
    if is_api and request.method not in ("GET", "HEAD", "OPTIONS") and not _same_origin(request):
        response = JSONResponse({"detail": "허용되지 않은 출처의 요청입니다"}, status_code=403)
    elif (is_api and request.app.state.require_auth and request.method != "OPTIONS"
          and path not in PUBLIC_PATHS and not path.startswith("/api/auth/")):
        def check() -> bool:
            with request.app.state.session_factory() as s:
                return svc.check_session(s, request.cookies.get(COOKIE), touch=path not in BACKGROUND_PATHS)

        if not await run_in_threadpool(check):
            response = JSONResponse({"detail": "로그인이 필요합니다", "code": "AUTH_REQUIRED"}, status_code=401)
    if response is None:
        response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if is_api and path != "/api/events":
        response.headers["Cache-Control"] = "no-store"
    return response


def _set_cookie(request: HttpRequest, response: Response, token: str) -> None:
    # 만료 시각을 주지 않아 브라우저를 닫으면 사라진다. HTTPS 로 접속한 경우에는 Secure 도 붙는다.
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/")


def _fail(e: svc.AuthError) -> HTTPException:
    headers = {"Retry-After": str(e.retry_after)} if e.retry_after else None
    return HTTPException(e.status, e.message, headers=headers)


class PasswordIn(BaseModel):
    password: str = Field(max_length=1024)


class ChangeIn(BaseModel):
    current: str = Field(max_length=1024)
    new: str = Field(max_length=1024)


@router.get("/status")
def status(request: HttpRequest, db: Session = Depends(get_db)):
    required = request.app.state.require_auth
    return {
        "configured": svc.is_configured(db),
        "authenticated": not required or svc.check_session(db, request.cookies.get(COOKIE), touch=False),
        "setup_allowed": is_local(request),
        "min_length": svc.MIN_LENGTH,
    }


@router.post("/setup")
def setup(body: PasswordIn, request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    if not is_local(request):
        raise HTTPException(403, "최초 암호는 서버가 설치된 PC에서 http://127.0.0.1 주소로 접속해 정해야 합니다")
    try:
        svc.setup(db, body.password)
        token = svc.login(db, body.password, _client(request))
    except svc.AuthError as e:
        raise _fail(e) from e
    audit.log(db, "auth.setup", "auth", None, actor=actor(request))
    db.commit()
    _set_cookie(request, response, token)
    return {"ok": True}


@router.post("/login")
def login(body: PasswordIn, request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    try:
        token = svc.login(db, body.password, _client(request))
    except svc.AuthError as e:
        audit.log(db, "auth.login_failed", "auth", None, actor=actor(request))
        db.commit()
        raise _fail(e) from e
    audit.log(db, "auth.login", "auth", None, actor=actor(request))
    db.commit()
    _set_cookie(request, response, token)
    return {"ok": True}


@router.post("/logout")
def logout(request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    svc.logout(db, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/password")
def change_password(body: ChangeIn, request: HttpRequest, response: Response, db: Session = Depends(get_db)):
    if not svc.check_session(db, request.cookies.get(COOKIE)):
        raise HTTPException(401, "로그인이 필요합니다")
    try:
        token = svc.change_password(db, body.current, body.new, _client(request))
    except svc.AuthError as e:
        # 현재 암호가 틀린 것은 로그인이 풀린 것이 아니므로 401 대신 422
        raise _fail(svc.AuthError(e.message, 422 if e.status == 401 else e.status, e.retry_after)) from e
    audit.log(db, "auth.password_change", "auth", None, actor=actor(request))
    db.commit()
    _set_cookie(request, response, token)
    return {"ok": True}
