"""암호 하나로 들어가는 로그인. 아이디는 없다.

- 암호는 원문을 저장하지 않고 scrypt(솔트 16바이트) 해시만 DB(auth_credential)에 둔다.
- 로그인하면 무작위 토큰을 쿠키로 주고 DB 에는 토큰의 SHA-256 만 남긴다(DB 가 새도 세션을 훔칠 수 없다).
- 세션은 조작이 없으면 IDLE, 조작이 있어도 LIFETIME 이 지나면 끝난다.
- 같은 주소에서 암호를 거듭 틀리면 점점 길게 잠근다.
- 암호를 잊으면 이 PC 에서 `python -m app.cli reset-password` 로 지우고 새로 정한다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db.models import AuthCredential, AuthSession, AuthThrottle

MIN_LENGTH, MAX_LENGTH = 10, 128
IDLE = timedelta(hours=1)
LIFETIME = timedelta(hours=12)
FREE_ATTEMPTS = 5                       # 이 횟수째 틀리면 잠그기 시작
FIRST_LOCK = timedelta(seconds=30)      # 이후 틀릴 때마다 두 배
MAX_LOCK = timedelta(minutes=15)
_N, _R, _P, _LEN = 2 ** 15, 8, 1, 32
# 확인·실패 기록을 한 번에 하나씩: 동시에 여러 번 보내 잠금 횟수를 건너뛰지 못하게 한다.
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


def is_configured(s: Session) -> bool:
    return s.get(AuthCredential, 1) is not None


def setup(s: Session, password: str) -> None:
    with _lock:
        if is_configured(s):
            raise AuthError("이미 암호가 설정되어 있습니다", 409)
        check_policy(password)
        s.add(AuthCredential(id=1, password_hash=hash_password(password)))
        s.commit()


def _verify_throttled(s: Session, password: str, client: str) -> None:
    """_lock 을 잡은 상태에서 호출. 틀리면 실패 횟수를 남기고(커밋) AuthError."""
    t = s.get(AuthThrottle, client)
    now = _now()
    if t and t.locked_until and t.locked_until > now:
        wait = int((t.locked_until - now).total_seconds()) + 1
        raise AuthError(f"암호를 여러 번 틀려 잠겼습니다. {wait}초 뒤에 다시 시도하세요", 429, wait)
    cred = s.get(AuthCredential, 1)
    if cred is None:
        raise AuthError("암호가 아직 설정되지 않았습니다", 409)
    if len(password) <= MAX_LENGTH and verify_hash(password, cred.password_hash):
        if t:
            s.delete(t)
        return
    if t is None:
        t = AuthThrottle(client=client, failures=0)
        s.add(t)
    t.failures += 1
    if t.failures >= FREE_ATTEMPTS:
        t.locked_until = now + min(MAX_LOCK, FIRST_LOCK * 2 ** min(t.failures - FREE_ATTEMPTS, 10))
    s.commit()
    raise AuthError("암호가 맞지 않습니다")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_session(s: Session) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    s.execute(delete(AuthSession).where((AuthSession.created_at < now - LIFETIME) | (AuthSession.last_seen < now - IDLE)))
    s.add(AuthSession(token_hash=_digest(token), created_at=now, last_seen=now))
    return token


def login(s: Session, password: str, client: str) -> str:
    with _lock:
        _verify_throttled(s, password, client)
        token = _new_session(s)
        s.commit()
        return token


def change_password(s: Session, current: str, new: str, client: str) -> str:
    """현재 암호를 확인해 바꾸고, 다른 세션은 모두 끊은 뒤 새 세션 토큰을 준다."""
    with _lock:
        _verify_throttled(s, current, client)
        check_policy(new)
        cred = s.get(AuthCredential, 1)
        cred.password_hash = hash_password(new)
        s.execute(delete(AuthSession))
        token = _new_session(s)
        s.commit()
        return token


def check_session(s: Session, token: str | None, *, touch: bool = True) -> bool:
    """touch=False: 화면이 스스로 보내는 주기 요청. 이것만으로는 세션이 연장되지 않는다."""
    if not token:
        return False
    row = s.scalar(select(AuthSession).where(AuthSession.token_hash == _digest(token)))
    if row is None:
        return False
    now = _now()
    if now - row.created_at > LIFETIME or now - row.last_seen > IDLE:
        s.delete(row)
        s.commit()
        return False
    if touch and now - row.last_seen > timedelta(seconds=30):     # 매 요청마다 쓰지 않는다
        row.last_seen = now
        s.commit()
    return True


def logout(s: Session, token: str | None) -> None:
    if token:
        s.execute(delete(AuthSession).where(AuthSession.token_hash == _digest(token)))
        s.commit()


def reset(s: Session) -> None:
    for model in (AuthCredential, AuthSession, AuthThrottle):
        s.execute(delete(model))
    s.commit()
