"""주민등록번호(RRN) DB 저장 암호화(AES-256-GCM)와 검색용 HMAC-SHA256 해시.

- DB 파일(var/happiness.db)과 백업 파일(var/backups/*.db)에 주민번호 원문이 남지 않도록 한다.
- 키는 환경변수 HAPPY_RRN_KEY(32바이트 urlsafe base64) 또는 var/.rrn.key 파일에 보관한다.
  백업 폴더(var/backups)에는 키가 들어가지 않으므로 백업 파일이 유출돼도 원문을 복원할 수 없다.
- 암호문 형식: 'enc:v1:<urlsafe_b64(12B_nonce + ciphertext + 16B_tag)>'
- 기존 평문 데이터는 읽기 시 그대로 통과하고, v9 마이그레이션 또는 다음 저장 시 암호화된다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

from .. import config

PREFIX = "enc:v1:"
_key_cache: dict[tuple[str, str], bytes] = {}


def _key_path() -> Path:
    if config.RRN_KEY_FILE:
        return Path(config.RRN_KEY_FILE)
    return Path(config.DATA_DIR) / ".rrn.key"


def _load_key() -> bytes:
    env_key = os.environ.get("HAPPY_RRN_KEY", "").strip()
    path = _key_path()
    cache_id = (env_key, str(path))
    cached = _key_cache.get(cache_id)
    if cached is not None:
        return cached

    if env_key:
        raw = base64.urlsafe_b64decode(env_key.encode("ascii"))
        if len(raw) != 32:
            raise ValueError("HAPPY_RRN_KEY 는 32바이트 urlsafe base64 여야 합니다")
        _key_cache[cache_id] = raw
        return raw

    if path.exists():
        raw = base64.urlsafe_b64decode(path.read_text(encoding="ascii").strip().encode("ascii"))
        if len(raw) == 32:
            _key_cache[cache_id] = raw
            return raw

    raw = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".key.tmp")
    tmp.write_text(base64.urlsafe_b64encode(raw).decode("ascii"), encoding="ascii")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    _key_cache[cache_id] = raw
    return raw


def is_encrypted(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt_rrn(value: str | None) -> str:
    if not value:
        return ""
    s = str(value).strip()
    if not s:
        return ""
    if is_encrypted(s):
        return s
    nonce = secrets.token_bytes(12)
    ct = AESGCM(_load_key()).encrypt(nonce, s.encode("utf-8"), None)
    return PREFIX + base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_rrn(value: str | None) -> str:
    if not value:
        return ""
    s = str(value)
    if not is_encrypted(s):
        return s
    blob = base64.urlsafe_b64decode(s[len(PREFIX):].encode("ascii"))
    nonce, ct = blob[:12], blob[12:]
    return AESGCM(_load_key()).decrypt(nonce, ct, None).decode("utf-8")


def rrn_hash(value: str | None) -> str:
    """정확 일치·중복 검사·가구주 매칭용 결정적 HMAC-SHA256 해시."""
    if not value:
        return ""
    s = decrypt_rrn(str(value)).strip()
    if not s:
        return ""
    return hmac.new(_load_key(), b"rrn:" + s.encode("utf-8"), hashlib.sha256).hexdigest()


class EncryptedRRN(TypeDecorator):
    """ORM 속성에서는 항상 평문 문자열로 다루고, DB 저장 시에만 AES-256-GCM 으로 암호화한다."""

    impl = String(160)
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str:  # noqa: ANN001
        if value is None or value == "":
            return ""
        return encrypt_rrn(value)

    def process_result_value(self, value: str | None, dialect) -> str:  # noqa: ANN001
        if value is None or value == "":
            return ""
        return decrypt_rrn(value)
