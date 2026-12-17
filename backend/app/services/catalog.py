"""기준 정보(자원 유형·세부분류·행정동·보호구분) 관리.

화면에서 추가·이름 변경·삭제할 수 있는 코드 목록이다. Setting 테이블에 저장하며, 저장된 목록에 없더라도
이미 요청·자원·배부·대상자·기탁자 데이터에서 쓰이는 값(엑셀 가져오기 등)은 목록에 함께 보여 관리할 수 있게 한다.
- 이름 변경: 해당 값을 쓰는 대상자·기탁자(·인접표)까지 함께 바꾼다(유형·세부분류는 코드 기준 저장이라 표시명만 바뀌어 일관).
- 삭제: 쓰이는 곳이 있으면 거부한다(먼저 다른 값으로 바꾸게 한다).
"""
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..codes import (
    ALLOWED_TYPE_ICONS, CATEGORIES, CATEGORY_LABELS, DISABILITY_GRADES, DISABILITY_TYPES, GENDERS, MEDICAL_AID_TYPES,
    PROTECTION_CLASSES, PROTECTION_WEIGHT, QUALIFICATIONS, TYPE_ICONS, TYPE_SHORTS, TYPES, VULNERABILITY_TAGS,
    _QUAL_SPLIT_RE, _TYPE_ALIASES, _squash,
)
from ..db.kv import get_setting, set_setting
from ..db.models import Allocation, Donor, Person, Request, Resource

KEY_DISTRICTS = "catalog.districts"
KEY_PROTECTION = "catalog.protection"
KEY_TYPES = "catalog.types"
KEY_QUALIFICATIONS = "catalog.qualifications"
KEY_DISABILITY_TYPES = "catalog.disability_types"
KEY_DISABILITY_GRADES = "catalog.disability_grades"
MAX_NAME = 20          # Person.protection_class 컬럼 길이
MAX_DISTRICT = 40      # Person.district 컬럼 길이
MAX_QUALIFICATION = 40
MAX_DISABILITY_TYPE = 20   # Person.disability_type 컬럼 길이
MAX_DISABILITY_GRADE = 20  # Person.disability_grade 컬럼 길이
MAX_TYPE_NAME = 30
MAX_TYPE_SHORT = 12
MAX_CAT_LABEL = 30
DEFAULT_WEIGHT = 0.3


class CatalogError(ValueError):
    """사용자가 고칠 수 있는 입력 오류. status 는 API 응답 코드."""

    def __init__(self, msg: str, status: int = 422):
        super().__init__(msg)
        self.status = status


def _load(s: Session, key: str):
    return get_setting(s, key)


def _save(s: Session, key: str, value) -> None:
    set_setting(s, key, value, flush=True)


def _find_type(items: list[dict], code: str) -> dict:
    cur = next((t for t in items if t["code"] == code), None)
    if cur is None:
        raise CatalogError("자원 유형을 찾을 수 없습니다", 404)
    return cur


def _find_category(cur: dict, cat_code: str) -> dict:
    cat = next((c for c in cur["categories"] if c["code"] == cat_code), None)
    if cat is None:
        raise CatalogError("세부분류를 찾을 수 없습니다", 404)
    return cat


def _check_code_unused(s: Session, *, req_col, res_col, alloc_col, code: str) -> None:
    rq = s.scalar(select(func.count()).select_from(Request).where(req_col == code)) or 0
    rs = s.scalar(select(func.count()).select_from(Resource).where(res_col == code)) or 0
    al = s.scalar(select(func.count()).select_from(Allocation).where(alloc_col == code)) or 0
    if rq or rs or al:
        raise CatalogError(f"요청 {rq}건·자원 {rs}건·배부 {al}건이 사용 중이라 삭제할 수 없습니다", 409)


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
    return [list(p) for p in (_load(s, "district_adjacency") or [])]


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


# ---------------- 자원 유형 & 세부분류 ----------------
def _default_types() -> list[dict]:
    return [
        {
            "code": code,
            "name": name,
            "short": TYPE_SHORTS.get(code, name),
            "icon": TYPE_ICONS.get(code, "shapes"),
            "categories": [{"code": c, "label": CATEGORY_LABELS.get(c, c)} for c in CATEGORIES.get(code, [])],
        }
        for code, name in TYPES.items()
    ]


def types_raw(s: Session) -> list[dict]:
    """[{code, name, short, icon, categories:[{code,label}]}] — 저장 목록 + DB에서만 쓰이는 코드 보강."""
    saved = _load(s, KEY_TYPES)
    items = [
        {**t, "categories": [dict(c) for c in t.get("categories", [])]}
        for t in (saved if saved is not None else _default_types())
    ]
    by_code = {t["code"]: t for t in items}

    used_types = (
        set(s.scalars(select(Request.type).distinct()))
        | set(s.scalars(select(Resource.type).distinct()))
        | set(s.scalars(select(Allocation.type).distinct()))
    )
    for tc in sorted(x for x in used_types if x and x not in by_code):
        entry = {"code": tc, "name": TYPES.get(tc, tc), "short": TYPE_SHORTS.get(tc, tc),
                 "icon": TYPE_ICONS.get(tc, "shapes"), "categories": []}
        items.append(entry)
        by_code[tc] = entry

    used_cats = (
        set(s.scalars(select(Request.category).distinct()))
        | set(s.scalars(select(Resource.category).distinct()))
        | set(s.scalars(select(Allocation.category).distinct()))
    )
    for cc in sorted(x for x in used_cats if x):
        tc = cc.split("_", 1)[0] if "_" in cc else ""
        if tc in by_code and not any(c["code"] == cc for c in by_code[tc]["categories"]):
            by_code[tc]["categories"].append({"code": cc, "label": CATEGORY_LABELS.get(cc, cc)})
    return items


def type_names(s: Session) -> dict[str, str]:
    return {t["code"]: t["name"] for t in types_raw(s)}


def type_icons(s: Session) -> dict[str, str]:
    return {t["code"]: t["icon"] for t in types_raw(s)}


def type_codes(s: Session) -> list[str]:
    return [t["code"] for t in types_raw(s)]


def category_labels(s: Session) -> dict[str, str]:
    return {c["code"]: c["label"] for t in types_raw(s) for c in t["categories"]}


def ai_taxonomy(s: Session) -> tuple[dict[str, str], dict[str, list[str]], dict[str, str]]:
    """AI 스키마·폴백·임베딩 라벨용 동적 코드표 (types_map, categories_map, cat_labels)."""
    items = types_raw(s)
    t_map = {t["code"]: t["name"] for t in items}
    c_map = {t["code"]: [c["code"] for c in t["categories"]] for t in items}
    c_labels = {c["code"]: c["label"] for t in items for c in t["categories"]}
    return t_map, c_map, c_labels


def type_of_category(s: Session, category: str | None) -> str:
    """동적 카탈로그 기준 세부분류 코드 → 소속 유형 코드(2~8자 커스텀 유형 지원)."""
    if not category:
        return ""
    for t in types_raw(s):
        if any(c["code"] == category for c in t["categories"]):
            return t["code"]
    return category.split("_", 1)[0] if "_" in category else ""


def default_category(s: Session, type_code: str) -> str:
    t = next((x for x in types_raw(s) if x["code"] == type_code), None)
    if not t or not t["categories"]:
        return f"{type_code}_ETC"
    etc = f"{type_code}_ETC"
    if any(c["code"] == etc for c in t["categories"]):
        return etc
    return t["categories"][0]["code"]


def normalize_type(s: Session, value) -> str:
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    items = types_raw(s)
    up = raw.upper()
    if any(t["code"] == up for t in items):
        return up
    for t in items:
        if raw in (t["name"], t["short"]):
            return t["code"]
    alias = _TYPE_ALIASES.get(raw, "")
    return alias if any(t["code"] == alias for t in items) else ""


def is_valid_category(s: Session, category: str | None, type_code: str | None = None) -> bool:
    if not category:
        return False
    for t in types_raw(s):
        if type_code is not None and t["code"] != type_code:
            continue
        if any(c["code"] == category for c in t["categories"]):
            return True
    return False


def code_table(s: Session) -> dict:
    items = types_raw(s)
    return {
        "types": [{"code": t["code"], "name": t["name"], "short": t["short"], "icon": t["icon"]} for t in items],
        "categories": {t["code"]: [{"code": c["code"], "label": c["label"]} for c in t["categories"]] for t in items},
        "protection_classes": protection_names(s),
        "districts": district_names(s),
        "genders": list(GENDERS),
        "vulnerability_tags": VULNERABILITY_TAGS,
        "qualifications": qualifications_raw(s),
        "disability_types": disability_types_raw(s),
        "disability_grades": disability_grades_raw(s),
        "medical_aid_types": list(MEDICAL_AID_TYPES),
    }


# ---------------- 복지 자격명 (수급자·차상위) ----------------
def qualifications_raw(s: Session) -> dict[str, list[str]]:
    saved = _load(s, KEY_QUALIFICATIONS)
    if not isinstance(saved, dict):
        return {k: list(v) for k, v in QUALIFICATIONS.items()}
    out = {k: list(saved.get(k) if isinstance(saved.get(k), list) else v) for k, v in QUALIFICATIONS.items()}
    for k, v in saved.items():
        if k not in out and isinstance(v, list):
            out[k] = list(v)
    return out


def qualification_names(s: Session) -> list[str]:
    return [q for qs in qualifications_raw(s).values() for q in qs]


def qualification_list(s: Session) -> list[dict]:
    counts: dict[str, int] = {}
    for qs in s.scalars(select(Person.qualifications)):
        for q in (qs or []):
            counts[q] = counts.get(q, 0) + 1
    return [
        {"group": cls, "items": [{"name": q, "count": counts.get(q, 0)} for q in names]}
        for cls, names in qualifications_raw(s).items()
    ]


def _clean_qualification(name) -> str:
    n = _clean(name, MAX_QUALIFICATION, "자격명")
    if _QUAL_SPLIT_RE.search(n):
        raise CatalogError("자격명에는 쉼표(,)·슬래시(/)·가운뎃점(·)·세미콜론(;)을 넣을 수 없습니다")
    return n


def qualification_add(s: Session, group: str, name) -> None:
    from . import roster as roster_svc

    items = qualifications_raw(s)
    if group not in items:
        raise CatalogError("자격분류를 찾을 수 없습니다", 404)
    n = _clean_qualification(name)
    sq = _squash(n)
    if any(_squash(x) == sq for qs in items.values() for x in qs):
        raise CatalogError("이미 있는 자격명입니다", 409)
    items[group].append(n)
    _save(s, KEY_QUALIFICATIONS, items)
    for p in s.scalars(select(Person)):
        if any(_squash(q) == sq for q in (p.qualifications or [])):
            roster_svc.apply_qualifications(s, p, p.qualifications)


def qualification_rename(s: Session, group: str, old: str, name) -> None:
    from . import roster as roster_svc

    items = qualifications_raw(s)
    if group not in items or old not in items[group]:
        raise CatalogError("자격명을 찾을 수 없습니다", 404)
    new = _clean_qualification(name)
    if new == old:
        return
    sq = _squash(new)
    if any(_squash(x) == sq for g, qs in items.items() for x in qs if not (g == group and x == old)):
        raise CatalogError("이미 있는 자격명입니다", 409)
    items[group] = [new if x == old else x for x in items[group]]
    _save(s, KEY_QUALIFICATIONS, items)
    for p in s.scalars(select(Person)):
        cur = list(p.qualifications or [])
        if old in cur:
            roster_svc.apply_qualifications(s, p, [new if x == old else x for x in cur])


def qualification_delete(s: Session, group: str, name: str) -> None:
    items = qualifications_raw(s)
    if group not in items or name not in items[group]:
        raise CatalogError("자격명을 찾을 수 없습니다", 404)
    used = sum(1 for qs in s.scalars(select(Person.qualifications)) if name in (qs or []))
    if used:
        raise CatalogError(f"{used}명의 대상자가 사용 중이라 삭제할 수 없습니다. 먼저 대상자의 자격을 변경하세요", 409)
    items[group] = [x for x in items[group] if x != name]
    _save(s, KEY_QUALIFICATIONS, items)


# ---------------- 장애유형 & 장애정도 ----------------
def _simple_raw(s: Session, key: str, defaults: list[str], col) -> list[str]:
    saved = _load(s, key)
    items = list(saved) if isinstance(saved, list) else list(defaults)
    known = set(items)
    used = [r for r in s.scalars(select(col).distinct().order_by(col)) if r and r not in known]
    return items + used


def _simple_list(s: Session, key: str, defaults: list[str], col) -> list[dict]:
    counts = dict(s.execute(select(col, func.count()).group_by(col)).all())
    return [{"name": n, "count": counts.get(n, 0)} for n in _simple_raw(s, key, defaults, col)]


def _simple_add(s: Session, key: str, defaults: list[str], col, max_len: int, label: str, name) -> None:
    n = _clean(name, max_len, label)
    items = _simple_raw(s, key, defaults, col)
    sq = _squash(n)
    if any(_squash(x) == sq for x in items):
        raise CatalogError(f"이미 있는 {label}입니다", 409)
    _save(s, key, items + [n])


def _simple_rename(s: Session, key: str, defaults: list[str], col, max_len: int, label: str, old: str, name) -> None:
    items = _simple_raw(s, key, defaults, col)
    if old not in items:
        raise CatalogError(f"{label}을(를) 찾을 수 없습니다", 404)
    new = _clean(name, max_len, label)
    if new == old:
        return
    sq = _squash(new)
    if any(_squash(x) == sq for x in items if x != old):
        raise CatalogError(f"이미 있는 {label}입니다", 409)
    for p in s.scalars(select(Person).where(col == old)):
        setattr(p, col.key, new)
    _save(s, key, [new if x == old else x for x in items])


def _simple_delete(s: Session, key: str, defaults: list[str], col, label: str, name: str) -> None:
    items = _simple_raw(s, key, defaults, col)
    if name not in items:
        raise CatalogError(f"{label}을(를) 찾을 수 없습니다", 404)
    used = s.scalar(select(func.count()).select_from(Person).where(col == name)) or 0
    if used:
        raise CatalogError(f"{used}명의 대상자가 사용 중이라 삭제할 수 없습니다. 먼저 다른 값으로 바꾸세요", 409)
    _save(s, key, [x for x in items if x != name])


def disability_types_raw(s: Session) -> list[str]:
    return _simple_raw(s, KEY_DISABILITY_TYPES, DISABILITY_TYPES, Person.disability_type)


def disability_type_list(s: Session) -> list[dict]:
    return _simple_list(s, KEY_DISABILITY_TYPES, DISABILITY_TYPES, Person.disability_type)


def disability_type_add(s: Session, name) -> None:
    _simple_add(s, KEY_DISABILITY_TYPES, DISABILITY_TYPES, Person.disability_type, MAX_DISABILITY_TYPE, "장애유형", name)


def disability_type_rename(s: Session, old: str, name) -> None:
    _simple_rename(s, KEY_DISABILITY_TYPES, DISABILITY_TYPES, Person.disability_type, MAX_DISABILITY_TYPE, "장애유형", old, name)


def disability_type_delete(s: Session, name: str) -> None:
    _simple_delete(s, KEY_DISABILITY_TYPES, DISABILITY_TYPES, Person.disability_type, "장애유형", name)


def disability_grades_raw(s: Session) -> list[str]:
    return _simple_raw(s, KEY_DISABILITY_GRADES, DISABILITY_GRADES, Person.disability_grade)


def disability_grade_list(s: Session) -> list[dict]:
    return _simple_list(s, KEY_DISABILITY_GRADES, DISABILITY_GRADES, Person.disability_grade)


def disability_grade_add(s: Session, name) -> None:
    _simple_add(s, KEY_DISABILITY_GRADES, DISABILITY_GRADES, Person.disability_grade, MAX_DISABILITY_GRADE, "장애정도", name)


def disability_grade_rename(s: Session, old: str, name) -> None:
    _simple_rename(s, KEY_DISABILITY_GRADES, DISABILITY_GRADES, Person.disability_grade, MAX_DISABILITY_GRADE, "장애정도", old, name)


def disability_grade_delete(s: Session, name: str) -> None:
    _simple_delete(s, KEY_DISABILITY_GRADES, DISABILITY_GRADES, Person.disability_grade, "장애정도", name)


def type_list(s: Session) -> list[dict]:
    req_t = dict(s.execute(select(Request.type, func.count()).group_by(Request.type)).all())
    res_t = dict(s.execute(select(Resource.type, func.count()).group_by(Resource.type)).all())
    alloc_t = dict(s.execute(select(Allocation.type, func.count()).group_by(Allocation.type)).all())
    req_c = dict(s.execute(select(Request.category, func.count()).where(Request.category.is_not(None)).group_by(Request.category)).all())
    res_c = dict(s.execute(select(Resource.category, func.count()).where(Resource.category != "").group_by(Resource.category)).all())
    alloc_c = dict(s.execute(select(Allocation.category, func.count()).where(Allocation.category != "").group_by(Allocation.category)).all())
    out = []
    for t in types_raw(s):
        tc = t["code"]
        cats = [{
            "code": c["code"], "label": c["label"],
            "requests": req_c.get(c["code"], 0), "resources": res_c.get(c["code"], 0),
            "allocations": alloc_c.get(c["code"], 0),
        } for c in t["categories"]]
        out.append({
            "code": tc, "name": t["name"], "short": t["short"], "icon": t["icon"],
            "requests": req_t.get(tc, 0), "resources": res_t.get(tc, 0), "allocations": alloc_t.get(tc, 0),
            "categories": cats,
        })
    return out


def _next_type_code(existing: set[str]) -> str:
    for a in "TUVWXYZABCDEFGHIJKLMNOPQRS":
        for b in "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            c = f"{a}{b}"
            if c not in existing:
                return c
    raise CatalogError("더 이상 유형 코드를 생성할 수 없습니다")


def type_add(s: Session, name, short="", icon="shapes", code=None) -> None:
    n = _clean(name, MAX_TYPE_NAME, "자원 유형")
    sh = _clean(short, MAX_TYPE_SHORT, "줄임말") if str(short or "").strip() else _clean(n[:MAX_TYPE_SHORT], MAX_TYPE_SHORT, "줄임말")
    ic = str(icon or "shapes").strip() or "shapes"
    if ic not in ALLOWED_TYPE_ICONS:
        raise CatalogError("허용되지 않는 아이콘입니다")
    items = types_raw(s)
    if any(t["name"] == n for t in items):
        raise CatalogError("이미 있는 자원 유형입니다", 409)
    existing = {t["code"] for t in items}
    if code is not None and str(code).strip():
        tc = str(code).strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{2,8}", tc):
            raise CatalogError("유형 코드는 영문 대문자·숫자 2~8자여야 합니다")
        if tc in existing:
            raise CatalogError("이미 있는 유형 코드입니다", 409)
    else:
        tc = _next_type_code(existing)
    items.append({
        "code": tc, "name": n, "short": sh, "icon": ic,
        "categories": [{"code": f"{tc}_ETC", "label": f"기타 {sh}"}],
    })
    _save(s, KEY_TYPES, items)


def type_update(s: Session, code: str, name=None, short=None, icon=None) -> None:
    items = types_raw(s)
    cur = _find_type(items, code)
    if name is not None:
        n = _clean(name, MAX_TYPE_NAME, "자원 유형")
        if n != cur["name"] and any(t["name"] == n for t in items):
            raise CatalogError("이미 있는 자원 유형입니다", 409)
        cur["name"] = n
    if short is not None:
        cur["short"] = _clean(short, MAX_TYPE_SHORT, "줄임말")
    if icon is not None:
        ic = str(icon).strip() or "shapes"
        if ic not in ALLOWED_TYPE_ICONS:
            raise CatalogError("허용되지 않는 아이콘입니다")
        cur["icon"] = ic
    _save(s, KEY_TYPES, items)


def type_delete(s: Session, code: str) -> None:
    items = types_raw(s)
    _find_type(items, code)
    if len(items) <= 1:
        raise CatalogError("자원 유형은 최소 1개가 있어야 합니다")
    _check_code_unused(s, req_col=Request.type, res_col=Resource.type, alloc_col=Allocation.type, code=code)
    _save(s, KEY_TYPES, [t for t in items if t["code"] != code])
    cd = _load(s, "cooldown_by_type")
    if isinstance(cd, dict) and code in cd:
        _save(s, "cooldown_by_type", {k: v for k, v in cd.items() if k != code})


def category_add(s: Session, type_code: str, label, code=None) -> None:
    items = types_raw(s)
    cur = _find_type(items, type_code)
    lbl = _clean(label, MAX_CAT_LABEL, "세부분류")
    if any(c["label"] == lbl for c in cur["categories"]):
        raise CatalogError("이미 있는 세부분류입니다", 409)
    existing = {c["code"] for t in items for c in t["categories"]}
    if code is not None and str(code).strip():
        cc = str(code).strip().upper()
        if not cc.startswith(f"{type_code}_") or not re.fullmatch(r"[A-Z0-9_]{4,20}", cc):
            raise CatalogError(f"분류 코드는 '{type_code}_'로 시작하는 영문 대문자·숫자여야 합니다")
        if cc in existing:
            raise CatalogError("이미 있는 분류 코드입니다", 409)
    else:
        n = 1
        while f"{type_code}_C{n}" in existing:
            n += 1
        cc = f"{type_code}_C{n}"
    cur["categories"].append({"code": cc, "label": lbl})
    _save(s, KEY_TYPES, items)


def category_update(s: Session, type_code: str, cat_code: str, label) -> None:
    items = types_raw(s)
    cur = _find_type(items, type_code)
    cat = _find_category(cur, cat_code)
    lbl = _clean(label, MAX_CAT_LABEL, "세부분류")
    if lbl != cat["label"] and any(c["label"] == lbl for c in cur["categories"]):
        raise CatalogError("이미 있는 세부분류입니다", 409)
    cat["label"] = lbl
    _save(s, KEY_TYPES, items)


def category_delete(s: Session, type_code: str, cat_code: str) -> None:
    items = types_raw(s)
    cur = _find_type(items, type_code)
    _find_category(cur, cat_code)
    if len(cur["categories"]) <= 1:
        raise CatalogError("유형당 세부분류는 최소 1개가 있어야 합니다")
    _check_code_unused(s, req_col=Request.category, res_col=Resource.category, alloc_col=Allocation.category, code=cat_code)
    cur["categories"] = [c for c in cur["categories"] if c["code"] != cat_code]
    _save(s, KEY_TYPES, items)
