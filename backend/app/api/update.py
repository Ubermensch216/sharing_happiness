"""프로그램 업데이트 API. 확인·적용은 서버가 설치된 PC 에서만 할 수 있다(LAN 접속자는 상태 조회만)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..services import audit
from ..services.update import UpdateError, Updater
from .auth import is_local
from .deps import actor, get_db

router = APIRouter(prefix="/api/update", tags=["update"])


def _updater(request: HttpRequest) -> Updater:
    return request.app.state.updater


def _local_only(request: HttpRequest) -> None:
    if not is_local(request):
        raise HTTPException(403, "업데이트는 프로그램이 설치된 PC에서 http://127.0.0.1 주소로 접속해 진행해 주세요")


@router.get("/status")
def status(request: HttpRequest):
    return {**_updater(request).status(), "local": is_local(request)}


@router.post("/check")
def check(request: HttpRequest):
    _local_only(request)
    try:
        return _updater(request).check()
    except UpdateError as e:
        raise HTTPException(409, str(e)) from e


class ApplyIn(BaseModel):
    target: str = Field(pattern=r"^[0-9a-f]{40}$")


@router.post("/apply", status_code=202)
def apply(body: ApplyIn, request: HttpRequest, db: Session = Depends(get_db)):
    _local_only(request)
    try:
        _updater(request).start(body.target)
    except UpdateError as e:
        raise HTTPException(409, str(e)) from e
    audit.log(db, "update.apply", "system", None, after={"target": body.target[:7]}, actor=actor(request))
    db.commit()
    return {"ok": True}
