"""기준 정보(행정동·보호구분) 관리.

화면에서 추가·이름 변경·삭제할 수 있는 코드 목록이다. Setting 테이블에 저장하며, 저장된 목록에 없더라도
이미 대상자·기탁자 데이터에서 쓰이는 값(엑셀 가져오기 등)은 목록에 함께 보여 관리할 수 있게 한다.
- 이름 변경: 해당 값을 쓰는 대상자·기탁자(·인접표)까지 함께 바꾼다.
- 삭제: 쓰이는 곳이 있으면 거부한다(먼저 다른 값으로 바꾸게 한다).
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..codes import PROTECTION_CLASSES, PROTECTION_WEIGHT
from ..db.models import Donor, Person, Setting

KEY_DISTRICTS = "catalog.districts"
KEY_PROTECTION = "catalog.protection"
MAX_NAME = 20          # Person.protection_class 컬럼 길이
MAX_DISTRICT = 40      # Person.district 컬럼 길이
DEFAULT_WEIGHT = 0.3


class CatalogError(ValueError):
    """사용자가 고칠 수 있는 입력 오류. status 는 API 응답 코드."""

    def __init__(self, msg: str, status: int = 422):
        super().__init__(msg)
        self.status = status


def _load(s: Session, key: str):
    row = s.get(Setting, key)
    return None if row is None else row.value


def _save(s: Session, key: str, value) -> None:
    row = s.get(Setting, key)
    if row is None:
        s.add(Setting(key=key, value=value))
    else:
        row.value = value
    s.flush()


def _clean(name, limit: int, label: str) -> str:
    n = str(name or "").strip()
    if not n:
        raise CatalogError(f"{label} 이름을 입력하세요")
    if len(n) > limit:
        raise CatalogError(f"{label} 이름은 {limit}자 이내여야 합니다")
    return n


def _weight(v) -> float:
    try:
        w = float(v)
    except (TypeError, ValueError) as e:
        raise CatalogError("취약도 점수는 숫자여야 합니다") from e
    if not 0.0 <= w <= 1.0:
        raise CatalogError("취약도 점수는 0~100 사이여야 합니다")
    return round(w, 2)


# ---------------- 보호구분 ----------------
def protection_raw(s: Session) -> list[dict]:
    """[{name, weight}] — 저장된 목록 + 데이터에서만 쓰이는 값(가중 0.3)."""
    saved = _load(s, KEY_PROTECTION)
    items = [dict(x) for x in saved] if saved is not None else [{"name": n, "weight": PROTECTION_WEIGHT[n]} for n in PROTECTION_CLASSES]
    known = {x["name"] for x in items}
    used = [r for r in s.scalars(select(Person.protection_class).distinct().order_by(Person.protection_class)) if r and r not in known]
    return items + [{"name": n, "weight": DEFAULT_WEIGHT} for n in used]


def protection_names(s: Session) -> list[str]:
    return [x["name"] for x in protection_raw(s)]


def protection_list(s: Session) -> list[dict]:
    counts = dict(s.execute(select(Person.protection_class, func.count()).group_by(Person.protection_class)).all())
    return [{**x, "count": counts.get(x["name"], 0)} for x in protection_raw(s)]


def protection_add(s: Session, name, weight) -> None:
    n, w = _clean(name, MAX_NAME, "보호구분"), _weight(weight)
    items = protection_raw(s)
    if any(x["name"] == n for x in items):
        raise CatalogError("이미 있는 보호구분입니다", 409)
    _save(s, KEY_PROTECTION, items + [{"name": n, "weight": w}])


def protection_update(s: Session, old: str, name=None, weight=None) -> None:
    items = protection_raw(s)
    cur = next((x for x in items if x["name"] == old), None)
    if cur is None:
        raise CatalogError("보호구분을 찾을 수 없습니다", 404)
    new = _clean(name, MAX_NAME, "보호구분") if name is not None else old
    if new != old and any(x["name"] == new for x in items):
        raise CatalogError("이미 있는 보호구분입니다", 409)
    if weight is not None:
        cur["weight"] = _weight(weight)
    cur["name"] = new
    if new != old:
        for p in s.scalars(select(Person).where(Person.protection_class == old)):
            p.protection_class = new
    _save(s, KEY_PROTECTION, items)


def protection_delete(s: Session, name: str) -> None:
    items = protection_raw(s)
    if not any(x["name"] == name for x in items):
        raise CatalogError("보호구분을 찾을 수 없습니다", 404)
    if len(items) <= 1:
        raise CatalogError("보호구분은 최소 1개가 있어야 합니다")
    n = s.scalar(select(func.count()).select_from(Person).where(Person.protection_class == name)) or 0
    if n:
        raise CatalogError(f"{n}명의 대상자가 사용 중이라 삭제할 수 없습니다. 먼저 다른 구분으로 바꾸세요", 409)
    _save(s, KEY_PROTECTION, [x for x in items if x["name"] != name])


# ---------------- 행정동 ----------------
def district_names(s: Session) -> list[str]:
    saved = _load(s, KEY_DISTRICTS) or []
    known = set(saved)
    used = set(s.scalars(select(Person.district).distinct())) | set(s.scalars(select(Donor.district).distinct()))
    return list(saved) + sorted(d for d in used if d and d not in known)


def district_list(s: Session) -> list[dict]:
    pc = dict(s.execute(select(Person.district, func.count()).group_by(Person.district)).all())
    dc = dict(s.execute(select(Donor.district, func.count()).group_by(Donor.district)).all())
    return [{"name": n, "persons": pc.get(n, 0), "donors": dc.get(n, 0)} for n in district_names(s)]


def district_add(s: Session, name) -> None:
    n = _clean(name, MAX_DISTRICT, "행정동")
    names = district_names(s)
    if n in names:
        raise CatalogError("이미 있는 행정동입니다", 409)
    _save(s, KEY_DISTRICTS, names + [n])


def _adjacency(s: Session) -> list[list[str]]:
    row = s.get(Setting, "district_adjacency")
    return [list(p) for p in (row.value if row else [])]


def district_rename(s: Session, old: str, name) -> None:
    names = district_names(s)
    if old not in names:
        raise CatalogError("행정동을 찾을 수 없습니다", 404)
    new = _clean(name, MAX_DISTRICT, "행정동")
    if new == old:
        return
    if new in names:
        raise CatalogError("이미 있는 행정동입니다", 409)
    for p in s.scalars(select(Person).where(Person.district == old)):
        p.district = new
    for d in s.scalars(select(Donor).where(Donor.district == old)):
        d.district = new
    adj = _adjacency(s)
    if any(old in pair for pair in adj):
        _save(s, "district_adjacency", [[new if x == old else x for x in pair] for pair in adj])
    _save(s, KEY_DISTRICTS, [new if n == old else n for n in names])


def district_delete(s: Session, name: str) -> None:
    names = district_names(s)
    if name not in names:
        raise CatalogError("행정동을 찾을 수 없습니다", 404)
    p = s.scalar(select(func.count()).select_from(Person).where(Person.district == name)) or 0
    d = s.scalar(select(func.count()).select_from(Donor).where(Donor.district == name)) or 0
    if p or d:
        raise CatalogError(f"대상자 {p}명·기탁자 {d}명이 사용 중이라 삭제할 수 없습니다. 먼저 다른 행정동으로 바꾸세요", 409)
    _save(s, KEY_DISTRICTS, [n for n in names if n != name])
    adj = _adjacency(s)
    if any(name in pair for pair in adj):
        _save(s, "district_adjacency", [pair for pair in adj if name not in pair])
