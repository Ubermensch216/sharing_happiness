"""기준 정보(행정동·보호구분) 관리 API. 설정 > 기준 정보 화면이 쓴다."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from sqlalchemy.orm import Session

from ..services import audit, catalog
from .deps import actor, get_db

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


def _all(db: Session) -> dict:
    return {"districts": catalog.district_list(db), "protection_classes": catalog.protection_list(db)}


def _run(db: Session, request: HttpRequest, action: str, entity: str, fn, **info):
    try:
        fn()
    except catalog.CatalogError as e:
        db.rollback()
        raise HTTPException(e.status, str(e)) from e
    audit.log(db, action, entity, None, after=info or None, actor=actor(request))
    db.commit()
    return _all(db)


@router.get("")
def get_all(db: Session = Depends(get_db)):
    return _all(db)


# ---- 행정동 ----
@router.post("/districts", status_code=201)
def district_add(body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.district.add", "district", lambda: catalog.district_add(db, body.get("name")), name=body.get("name"))


@router.patch("/districts/{name}")
def district_rename(name: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.district.rename", "district", lambda: catalog.district_rename(db, name, body.get("name")), old=name, new=body.get("name"))


@router.delete("/districts/{name}")
def district_delete(name: str, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.district.delete", "district", lambda: catalog.district_delete(db, name), name=name)


# ---- 보호구분 ----
@router.post("/protection", status_code=201)
def protection_add(body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.protection.add", "protection", lambda: catalog.protection_add(db, body.get("name"), body.get("weight", 0.3)),
                name=body.get("name"), weight=body.get("weight", 0.3))


@router.patch("/protection/{name}")
def protection_update(name: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.protection.update", "protection",
                lambda: catalog.protection_update(db, name, body.get("name"), body.get("weight")), old=name, **{k: body[k] for k in ("name", "weight") if k in body})


@router.delete("/protection/{name}")
def protection_delete(name: str, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.protection.delete", "protection", lambda: catalog.protection_delete(db, name), name=name)
