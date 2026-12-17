"""기준 정보(자원 유형·세부분류·행정동·보호구분) 관리 API. 설정 > 기준 정보 화면이 쓴다."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request as HttpRequest
from sqlalchemy.orm import Session

from ..services import audit, catalog
from .deps import actor, get_db

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


def _all(db: Session) -> dict:
    return {
        "districts": catalog.district_list(db),
        "protection_classes": catalog.protection_list(db),
        "types": catalog.type_list(db),
        "qualifications": catalog.qualification_list(db),
        "disability_types": catalog.disability_type_list(db),
        "disability_grades": catalog.disability_grade_list(db),
    }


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


# ---- 자원 유형 & 세부분류 ----
@router.post("/types", status_code=201)
def type_add(body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.type.add", "type",
                lambda: catalog.type_add(db, body.get("name"), body.get("short", ""), body.get("icon", "shapes"), body.get("code")),
                name=body.get("name"), short=body.get("short", ""), icon=body.get("icon", "shapes"))


@router.patch("/types/{code}")
def type_update(code: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.type.update", "type",
                lambda: catalog.type_update(db, code, body.get("name"), body.get("short"), body.get("icon")),
                code=code, **{k: body[k] for k in ("name", "short", "icon") if k in body})


@router.delete("/types/{code}")
def type_delete(code: str, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.type.delete", "type", lambda: catalog.type_delete(db, code), code=code)


@router.post("/types/{type_code}/categories", status_code=201)
def category_add(type_code: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.category.add", "category",
                lambda: catalog.category_add(db, type_code, body.get("label"), body.get("code")),
                type_code=type_code, label=body.get("label"))


@router.patch("/types/{type_code}/categories/{cat_code}")
def category_update(type_code: str, cat_code: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.category.update", "category",
                lambda: catalog.category_update(db, type_code, cat_code, body.get("label")),
                type_code=type_code, cat_code=cat_code, label=body.get("label"))


@router.delete("/types/{type_code}/categories/{cat_code}")
def category_delete(type_code: str, cat_code: str, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.category.delete", "category",
                lambda: catalog.category_delete(db, type_code, cat_code), type_code=type_code, cat_code=cat_code)


# ---- 복지 자격명 (수급자·차상위) ----
@router.post("/qualifications/{group}", status_code=201)
def qualification_add(group: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.qualification.add", "qualification",
                lambda: catalog.qualification_add(db, group, body.get("name")), group=group, name=body.get("name"))


@router.patch("/qualifications/{group}/{name}")
def qualification_rename(group: str, name: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.qualification.rename", "qualification",
                lambda: catalog.qualification_rename(db, group, name, body.get("name")), group=group, old=name, new=body.get("name"))


@router.delete("/qualifications/{group}/{name}")
def qualification_delete(group: str, name: str, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.qualification.delete", "qualification",
                lambda: catalog.qualification_delete(db, group, name), group=group, name=name)


# ---- 장애유형 & 장애정도 ----
@router.post("/disability-types", status_code=201)
def disability_type_add(body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.disability_type.add", "disability_type",
                lambda: catalog.disability_type_add(db, body.get("name")), name=body.get("name"))


@router.patch("/disability-types/{name}")
def disability_type_rename(name: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.disability_type.rename", "disability_type",
                lambda: catalog.disability_type_rename(db, name, body.get("name")), old=name, new=body.get("name"))


@router.delete("/disability-types/{name}")
def disability_type_delete(name: str, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.disability_type.delete", "disability_type",
                lambda: catalog.disability_type_delete(db, name), name=name)


@router.post("/disability-grades", status_code=201)
def disability_grade_add(body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.disability_grade.add", "disability_grade",
                lambda: catalog.disability_grade_add(db, body.get("name")), name=body.get("name"))


@router.patch("/disability-grades/{name}")
def disability_grade_rename(name: str, body: dict, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.disability_grade.rename", "disability_grade",
                lambda: catalog.disability_grade_rename(db, name, body.get("name")), old=name, new=body.get("name"))


@router.delete("/disability-grades/{name}")
def disability_grade_delete(name: str, request: HttpRequest, db: Session = Depends(get_db)):
    return _run(db, request, "catalog.disability_grade.delete", "disability_grade",
                lambda: catalog.disability_grade_delete(db, name), name=name)
