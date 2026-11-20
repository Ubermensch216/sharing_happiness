"""기관 표시 설정: 시스템 아이콘(로고)과 기관명. 화면 맨 위 헤더에 쓰인다.

/api/settings 와 따로 둔 이유: 이미지가 설정 전체 저장·감사 로그(before/after)에 매번 실려 나가지 않게 하려는 것.
이미지는 Setting 테이블에 base64 로 저장한다(별도 파일 관리·백업 누락이 없고 DB 백업에 함께 들어간다).
"""
from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Depends, File, HTTPException, Request as HttpRequest, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..db.models import Setting
from ..services import audit
from .deps import actor, get_db

router = APIRouter(prefix="/api/branding", tags=["branding"])

MAX_LOGO_BYTES = 512 * 1024
MAX_ORG_NAME = 30
# SVG 는 스크립트를 품을 수 있어 받지 않는다. 확장자·Content-Type 이 아니라 파일 첫 바이트로 판별한다.
_MAGIC: list[tuple[bytes, str]] = [(b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif")]


def sniff_image(data: bytes) -> str | None:
    for magic, mime in _MAGIC:
        if data.startswith(magic):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _get(db: Session, key: str, default=None):
    row = db.get(Setting, key)
    return default if row is None else row.value


def _put(db: Session, key: str, value) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def _view(db: Session) -> dict:
    logo = _get(db, "logo")
    return {"org_name": _get(db, "org_name", "") or "",
            "logo_url": f"/api/branding/logo?v={logo['v']}" if logo else None}


@router.get("")
def branding_get(db: Session = Depends(get_db)):
    return _view(db)


@router.put("")
def branding_put(body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    name = body.get("org_name", "")
    if not isinstance(name, str):
        raise HTTPException(422, "기관명은 글자여야 합니다")
    name = " ".join(name.split())          # 앞뒤·중복 공백 정리(줄바꿈 포함)
    if len(name) > MAX_ORG_NAME:
        raise HTTPException(422, f"기관명은 {MAX_ORG_NAME}자 이내로 입력하세요")
    before = _get(db, "org_name", "")
    _put(db, "org_name", name)
    audit.log(db, "branding.org_name", "setting", None, before=before, after=name, actor=actor(request))
    db.commit()
    return _view(db)


@router.post("/logo")
async def logo_put(request: HttpRequest, file: UploadFile = File(...), db: Session = Depends(get_db)):
    data = await file.read(MAX_LOGO_BYTES + 1)
    if len(data) > MAX_LOGO_BYTES:
        raise HTTPException(413, "이미지가 너무 큽니다 (최대 512KB)")
    mime = sniff_image(data)
    if mime is None:
        raise HTTPException(415, "PNG·JPG·GIF·WEBP 이미지만 등록할 수 있습니다")
    prev = _get(db, "logo")
    _put(db, "logo", {"mime": mime, "b64": base64.b64encode(data).decode("ascii"), "v": (prev["v"] + 1) if prev else 1})
    audit.log(db, "branding.logo", "setting", None, before=bool(prev), after={"mime": mime, "bytes": len(data)}, actor=actor(request))
    db.commit()
    return _view(db)


@router.delete("/logo")
def logo_delete(request: HttpRequest, db: Session = Depends(get_db)):
    row = db.get(Setting, "logo")
    if row is not None:
        db.delete(row)
        audit.log(db, "branding.logo", "setting", None, before=True, after=False, actor=actor(request))
        db.commit()
    return _view(db)


@router.get("/logo")
def logo_get(v: int = 0, db: Session = Depends(get_db)):
    logo = _get(db, "logo")
    if not logo:
        raise HTTPException(404, "등록된 아이콘이 없습니다")
    try:
        body = base64.b64decode(logo["b64"], validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(500, "저장된 아이콘이 손상되었습니다") from e
    # 주소에 버전(v)이 붙으므로 오래 캐시해도 교체하면 새 주소가 된다.
    return Response(body, media_type=logo["mime"], headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})
