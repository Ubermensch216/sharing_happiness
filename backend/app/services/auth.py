"""경량 RBAC 인증 서비스(admin | staff | viewer). 단일 암호 모드와 100% 하위 호환.

- 최초 설정 시 기본 관리자(admin) 계정을 생성하며, 활성 계정이 1개뿐일 때는 아이디 없이 암호만으로 로그인할 수 있다.
- 암호는 원문을 저장하지 않고 scrypt(솔트 16바이트) 해시만 DB(auth_user)에 둔다.
- scrypt 연산은 전역 _lock 밖에서 실행해 LAN 다중 접속 시 로그인 직렬화 DoS 를 방지한다.
- 로그인하면 무작위 토큰을 쿠키로 주고 DB 에는 토큰의 SHA-256 만 남긴다.
- 세션은 조작이 없으면 IDLE, 조작이 있어도 LIFETIME 이 지나면 끝난다.
- 같은 주소에서 암호를 거듭 틀리면 점점 길게 잠근다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import threading
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..db.models import AuthCredential, AuthSession, AuthThrottle, AuthUser

MIN_LENGTH, MAX_LENGTH = 10, 128
IDLE = timedelta(hours=1)
LIFETIME = timedelta(hours=12)
FREE_ATTEMPTS = 5                       # 이 횟수째 틀리면 잠그기 시작
FIRST_LOCK = timedelta(seconds=30)      # 이후 틀릴 때마다 두 배
MAX_LOCK = timedelta(minutes=15)
_N, _R, _P, _LEN = 2 ** 15, 8, 1, 32
ROLES = ("admin", "staff", "viewer")
_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")
# 실패 횟수 조회·갱신만 짧게 직렬화(느린 scrypt 는 락 밖에서 실행)
_lock = threading.Lock()


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401, retry_after: int | None = None):
        super().__init__(message)
        self.message, self.status, self.retry_after = message, status, retry_after


def _now() -> datetime:
    return datetime.now()


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=_LEN, maxmem=256 * n * r)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(_scrypt(password, salt, _N, _R, _P))}"


def verify_hash(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        got = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(got, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def check_policy(password: str) -> None:
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise AuthError(f"암호는 {MIN_LENGTH}자 이상 {MAX_LENGTH}자 이하여야 합니다", 422)
    kinds = (any(c.isalpha() for c in password), any(c.isdigit() for c in password),
             any(not c.isalnum() for c in password))
    if sum(kinds) < 2 or len(set(password)) < 5:
        raise AuthError("글자·숫자·기호 중 두 가지 이상을 섞고, 서로 다른 문자를 5개 이상 쓰세요", 422)


def normalize_username(raw: str) -> str:
    u = (raw or "").strip().lower()
    if not _USERNAME_RE.match(u):
        raise AuthError("아이디는 영문 소문자·숫자(._- 포함) 2~32자여야 합니다", 422)
    return u


def _ensure_legacy_migrated(s: Session) -> None:
    """레거시 AuthCredential 만 있는 경우 기본 admin 계정으로 자동 동기화."""
    if s.scalar(select(func.count()).select_from(AuthUser)):
        return
    cred = s.get(AuthCredential, 1)
    if cred is not None:
        s.add(AuthUser(username="admin", display_name="관리자", role="admin", password_hash=cred.password_hash, active=True))
        s.flush()


def is_configured(s: Session) -> bool:
    _ensure_legacy_migrated(s)
    return bool(s.scalar(select(func.count()).select_from(AuthUser)))


def is_multi_user(s: Session) -> bool:
    _ensure_legacy_migrated(s)
    return (s.scalar(select(func.count()).select_from(AuthUser).where(AuthUser.active.is_(True))) or 0) > 1


def _sync_legacy_credential(s: Session, user: AuthUser) -> None:
    if user.role != "admin":
        return
    cred = s.get(AuthCredential, 1)
    if cred is None:
        s.add(AuthCredential(id=1, password_hash=user.password_hash))
    else:
        cred.password_hash = user.password_hash


def setup(s: Session, password: str, username: str = "admin", display_name: str = "관리자") -> AuthUser:
    check_policy(password)
    uname = normalize_username(username or "admin")
    dname = (display_name or "").strip()[:60] or "관리자"
    pw_hash = hash_password(password)       # 느린 scrypt 는 락 밖에서 계산
    with _lock:
        if is_configured(s):
            raise AuthError("이미 암호가 설정되어 있습니다", 409)
        user = AuthUser(username=uname, display_name=dname, role="admin", password_hash=pw_hash, active=True)
        s.add(user)
        s.flush()
        _sync_legacy_credential(s, user)
        s.commit()
        return user


def _check_throttle_locked(s: Session, client: str) -> None:
    t = s.get(AuthThrottle, client)
    now = _now()
    if t and t.locked_until and t.locked_until > now:
        wait = int((t.locked_until - now).total_seconds()) + 1
        raise AuthError(f"암호를 여러 번 틀려 잠겼습니다. {wait}초 뒤에 다시 시도하세요", 429, wait)


def _record_failure_locked(s: Session, client: str) -> None:
    now = _now()
    t = s.get(AuthThrottle, client)
    if t is None:
        t = AuthThrottle(client=client, failures=0)
        s.add(t)
    t.failures += 1
    if t.failures >= FREE_ATTEMPTS:
        t.locked_until = now + min(MAX_LOCK, FIRST_LOCK * 2 ** min(t.failures - FREE_ATTEMPTS, 10))
    s.commit()


def _resolve_login_target(s: Session, username: str) -> AuthUser | None:
    _ensure_legacy_migrated(s)
    uname = (username or "").strip().lower()
    if uname:
        return s.scalar(select(AuthUser).where(AuthUser.username == uname, AuthUser.active.is_(True)))
    active_users = list(s.scalars(select(AuthUser).where(AuthUser.active.is_(True)).order_by(AuthUser.id).limit(2)))
    if not active_users:
        raise AuthError("암호가 아직 설정되지 않았습니다", 409)
    if len(active_users) > 1:
        raise AuthError("아이디를 입력하세요", 422)
    return active_users[0]


def _verify_user_password(s: Session, password: str, client: str, username: str = "", user_id: int | None = None) -> AuthUser:
    """잠금 확인(락 안) → scrypt 검증(락 밖) → 결과 반영(락 안)."""
    with _lock:
        _check_throttle_locked(s, client)
        if user_id is not None:
            user = s.get(AuthUser, user_id)
            if user is None or not user.active:
                raise AuthError("계정을 찾을 수 없습니다")
        else:
            user = _resolve_login_target(s, username)
        stored = user.password_hash if user is not None else ""
        uid = user.id if user is not None else None

    ok = bool(stored) and len(password) <= MAX_LENGTH and verify_hash(password, stored)

    with _lock:
        _check_throttle_locked(s, client)
        if ok and uid is not None:
            t = s.get(AuthThrottle, client)
            if t:
                s.delete(t)
            fresh = s.get(AuthUser, uid)
            if fresh is not None and fresh.active:
                return fresh
        _record_failure_locked(s, client)
        raise AuthError("암호가 맞지 않습니다" if not username else "아이디 또는 암호가 맞지 않습니다")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_session(s: Session, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    s.execute(delete(AuthSession).where((AuthSession.created_at < now - LIFETIME) | (AuthSession.last_seen < now - IDLE)))
    s.add(AuthSession(token_hash=_digest(token), user_id=user_id, created_at=now, last_seen=now))
    return token


def login(s: Session, password: str, client: str, username: str = "") -> tuple[str, AuthUser]:
    user = _verify_user_password(s, password, client, username=username)
    with _lock:
        token = _new_session(s, user.id)
        s.commit()
        return token, user


def change_password(s: Session, current: str, new: str, client: str, user_id: int | None = None) -> str:
    """현재 암호를 확인해 바꾸고, 해당 계정의 다른 세션은 모두 끊은 뒤 새 세션 토큰을 준다."""
    user = _verify_user_password(s, current, client, user_id=user_id)
    check_policy(new)
    new_hash = hash_password(new)
    with _lock:
        u = s.get(AuthUser, user.id)
        assert u is not None
        u.password_hash = new_hash
        _sync_legacy_credential(s, u)
        s.execute(delete(AuthSession).where((AuthSession.user_id == u.id) | (AuthSession.user_id.is_(None))))
        token = _new_session(s, u.id)
        s.commit()
        return token


def check_session_user(s: Session, token: str | None, *, touch: bool = True) -> AuthUser | None:
    """touch=False: 화면이 스스로 보내는 주기 요청. 이것만으로는 세션이 연장되지 않는다."""
    if not token:
        return None
    row = s.scalar(select(AuthSession).where(AuthSession.token_hash == _digest(token)))
    if row is None:
        return None
    now = _now()
    if now - row.created_at > LIFETIME or now - row.last_seen > IDLE:
        s.delete(row)
        s.commit()
        return None
    _ensure_legacy_migrated(s)
    user = s.get(AuthUser, row.user_id) if row.user_id else s.scalar(
        select(AuthUser).where(AuthUser.role == "admin", AuthUser.active.is_(True)).order_by(AuthUser.id))
    if user is None or not user.active:
        s.delete(row)
        s.commit()
        return None
    if row.user_id != user.id:
        row.user_id = user.id
        s.commit()
    if touch and now - row.last_seen > timedelta(seconds=30):     # 매 요청마다 쓰지 않는다
        row.last_seen = now
        s.commit()
    return user


def check_session(s: Session, token: str | None, *, touch: bool = True) -> bool:
    return check_session_user(s, token, touch=touch) is not None


def logout(s: Session, token: str | None) -> None:
    if token:
        s.execute(delete(AuthSession).where(AuthSession.token_hash == _digest(token)))
        s.commit()


def reset(s: Session) -> None:
    for model in (AuthUser, AuthCredential, AuthSession, AuthThrottle):
        s.execute(delete(model))
    s.commit()


# ---------------- 사용자(RBAC) 관리 ----------------
def user_out(u: AuthUser) -> dict:
    return {
        "id": u.id, "username": u.username, "display_name": u.display_name or u.username,
        "role": u.role, "active": bool(u.active),
        "created_at": u.created_at.isoformat(sep=" ", timespec="seconds") if u.created_at else None,
    }


def list_users(s: Session) -> list[dict]:
    _ensure_legacy_migrated(s)
    return [user_out(u) for u in s.scalars(select(AuthUser).order_by(AuthUser.id))]


def _active_admin_count(s: Session, exclude_id: int | None = None) -> int:
    q = select(func.count()).select_from(AuthUser).where(AuthUser.role == "admin", AuthUser.active.is_(True))
    if exclude_id is not None:
        q = q.where(AuthUser.id != exclude_id)
    return int(s.scalar(q) or 0)


def create_user(s: Session, username: str, display_name: str, role: str, password: str) -> AuthUser:
    uname = normalize_username(username)
    if role not in ROLES:
        raise AuthError(f"권한은 {ROLES} 중 하나여야 합니다", 422)
    check_policy(password)
    dname = (display_name or "").strip()[:60] or uname
    pw_hash = hash_password(password)
    with _lock:
        _ensure_legacy_migrated(s)
        if s.scalar(select(AuthUser.id).where(AuthUser.username == uname)) is not None:
            raise AuthError("이미 사용 중인 아이디입니다", 409)
        u = AuthUser(username=uname, display_name=dname, role=role, password_hash=pw_hash, active=True)
        s.add(u)
        s.commit()
        return u


def update_user(s: Session, uid: int, *, display_name: str | None = None, role: str | None = None,
                active: bool | None = None, password: str | None = None) -> AuthUser:
    pw_hash: str | None = None
    if password:
        check_policy(password)
        pw_hash = hash_password(password)
    if role is not None and role not in ROLES:
        raise AuthError(f"권한은 {ROLES} 중 하나여야 합니다", 422)
    with _lock:
        u = s.get(AuthUser, uid)
        if u is None:
            raise AuthError("사용자를 찾을 수 없습니다", 404)
        next_role = role if role is not None else u.role
        next_active = active if active is not None else bool(u.active)
        if u.role == "admin" and u.active and (next_role != "admin" or not next_active):
            if _active_admin_count(s, exclude_id=u.id) == 0:
                raise AuthError("최소 1명의 활성 관리자가 필요합니다", 409)
        if display_name is not None:
            u.display_name = display_name.strip()[:60] or u.username
        u.role = next_role
        u.active = next_active
        if pw_hash is not None:
            u.password_hash = pw_hash
            _sync_legacy_credential(s, u)
        if not u.active or pw_hash is not None or role is not None:
            s.execute(delete(AuthSession).where(AuthSession.user_id == u.id))
        s.commit()
        return u


def delete_user(s: Session, uid: int, current_user_id: int | None = None) -> AuthUser:
    with _lock:
        u = s.get(AuthUser, uid)
        if u is None:
            raise AuthError("사용자를 찾을 수 없습니다", 404)
        if current_user_id is not None and u.id == current_user_id:
            raise AuthError("현재 로그인한 자신의 계정은 삭제할 수 없습니다", 409)
        if u.role == "admin" and u.active and _active_admin_count(s, exclude_id=u.id) == 0:
            raise AuthError("최소 1명의 활성 관리자가 필요합니다", 409)
        s.execute(delete(AuthSession).where(AuthSession.user_id == u.id))
        s.delete(u)
        s.commit()
        return u
