"""엑셀 가져오기 (기존 headerMap 호환) + 이관 리포트.

- 대상자 시트 → person + request (사람과 요청 분리, 해결여부 Y → fulfilled)
- 자원 시트 → donor + resource
- 배부 시트 → allocation(source=import, status=delivered), 자원/요청/사람에 ID로 연결
재실행해도 같은 행이 중복 생성되지 않는다(멱등).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

import openpyxl
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai.fallback_rules import infer_category
from ..codes import normalize_gender, normalize_type, parse_rrn, type_of_category
from ..db.models import Allocation, Donor, Person, Request, Resource
from ..services.allocation import recompute_resource_allocated

BENEFICIARY_MAP = {
    "성명": "name", "성별": "gender", "주민등록번호": "rrn", "주민번호": "rrn",
    "보호구분": "protection_class", "행정동": "district", "생년월일": "birth_date",
    "요청월": "month", "요청일": "requested_at", "요청유형": "type", "세부요청내용": "detail", "해결여부": "solved",
}
RESOURCE_MAP = {
    "기탁자성명": "donor_name", "기탁자연락처": "donor_phone", "기탁자주소": "donor_addr",
    "기탁월": "month", "기탁일": "donated_at", "자원유형": "type", "자원분류": "category",
    "자원내용": "description", "단가": "unit_price", "수량": "qty", "총수량": "qty",
    "유통기한": "expires_at",
}
ALLOCATION_MAP = {
    "배부월": "month", "배부일": "allocate_date", "성명": "name", "성별": "gender",
    "주민등록번호": "rrn", "주민번호": "rrn", "보호구분": "protection_class",
    "행정동": "district", "자원유형": "type", "자원분류": "category", "자원내용": "description",
    "단가": "unit_price", "수량": "qty", "기탁자성명": "donor_name",
}
MAPS = {"beneficiaries": BENEFICIARY_MAP, "resources": RESOURCE_MAP, "allocations": ALLOCATION_MAP}
KNOWN_IGNORED = {"연번", "총액"}

FIELD_LABEL = {
    "name": "성명", "gender": "성별", "rrn": "주민등록번호", "protection_class": "보호구분", "district": "행정동", "birth_date": "생년월일",
    "month": "월", "requested_at": "요청일",
    "type": "유형", "detail": "세부 내용", "solved": "해결여부", "donor_name": "기탁자 성명", "donor_phone": "기탁자 연락처",
    "donor_addr": "기탁자 주소", "donated_at": "기탁일", "category": "세부분류", "description": "자원 내용",
    "unit_price": "단가", "qty": "수량", "expires_at": "유통기한", "allocate_date": "배부일",
}


# ---------------- 값 정규화 ----------------
def parse_date(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < float(v) < 80000:  # 엑셀 일련번호
        return (datetime(1899, 12, 30) + timedelta(days=float(v))).date()
    t = str(v).strip().replace(".", "-").replace("/", "-")
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    return None


def normalize_month(month_v: Any, d: date | None) -> str:
    if month_v not in (None, ""):
        m = re.match(r"^(\d{4})[-./](\d{1,2})", str(month_v).strip())
        if m:
            return f"{int(m[1]):04d}-{int(m[2]):02d}"
    return d.strftime("%Y-%m") if d else ""


def to_int(v: Any, default: int = 0) -> int:
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (TypeError, ValueError):
        return default


def detect_kind(headers: list[str]) -> str | None:
    h = set(headers)
    if {"배부월", "배부일"} & h or ("성명" in h and "기탁자성명" in h):
        return "allocations"
    if "기탁자성명" in h:
        return "resources"
    if {"요청유형", "세부요청내용", "해결여부"} & h:      # 성명 열 이름이 달라도 판별 가능(헤더 매핑 단계에서 보완)
        return "beneficiaries"
    return None


def read_sheet(source: str | Path | bytes) -> tuple[list[str], list[dict[str, Any]]]:
    wb = openpyxl.load_workbook(BytesIO(source) if isinstance(source, bytes) else source, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return [], []
    headers = [str(c).strip() if c is not None else "" for c in rows[0]]
    out = []
    for r in rows[1:]:
        if all(c in (None, "") for c in r):
            continue
        out.append({headers[i]: r[i] for i in range(min(len(headers), len(r))) if headers[i]})
    return headers, out


def map_row(raw: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for h, v in raw.items():
        f = mapping.get(h)
        if f and v not in (None, ""):
            out[f] = v
    return out


def district_from_addr(addr: str) -> str:
    m = re.search(r"([가-힣0-9]+동)(?=\s|$|\d)", addr or "")
    return m.group(1) if m else ""


# ---------------- 가져오기 본체 ----------------
class Importer:
    def __init__(self, s: Session, extra_map: dict[str, str] | None = None):
        self.s = s
        self.extra = extra_map or {}          # 사용자가 확인한 추가 헤더 매핑(헤더 → 필드)
        self.persons: dict[tuple[str, str, str], Person] = {
            (p.name, p.district, p.protection_class): p for p in s.scalars(select(Person))
        }
        self.donors: dict[tuple[str, str], Donor] = {(d.name, d.phone): d for d in s.scalars(select(Donor))}

    def _upsert_person(self, d: dict[str, Any], *, history_only: bool = False) -> tuple[Person, bool]:
        """(성명, 행정동, 보호구분)으로 대상자를 조회·생성하고 비어 있는 생년월일/성별을 보강."""
        name = str(d.get("name", "")).strip()
        dist = str(d.get("district", "")).strip()
        prot = str(d.get("protection_class", "일반")).strip() or "일반"
        key = (name, dist, prot)
        rrn_bd, rrn_gender = parse_rrn(d.get("rrn"))
        bd = (parse_date(d.get("birth_date")) if not history_only else None) or rrn_bd
        gender = normalize_gender(d.get("gender")) or rrn_gender
        person = self.persons.get(key)
        if person is None:
            person = Person(name=name, gender=gender, district=dist, protection_class=prot,
                            birth_date=bd, birth_year=bd.year if bd else None, history_only=history_only)
            self.s.add(person)
            self.s.flush()
            self.persons[key] = person
            return person, True
        if bd is not None and person.birth_date is None:
            person.birth_date = bd
            person.birth_year = bd.year
        if gender and not person.gender:
            person.gender = gender
        return person, False

    # --- 대상자 ---
    def import_beneficiaries(self, rows: list[dict]) -> dict:
        created_p = created_r = skipped = invalid = 0
        existing = {(r.person_id, r.type, r.requested_at, r.month, r.detail) for r in self.s.scalars(select(Request))}
        for raw in rows:
            d = map_row(raw, {**BENEFICIARY_MAP, **self.extra})
            name = str(d.get("name", "")).strip()
            t = normalize_type(d.get("type"))
            if not name or not t:
                invalid += 1
                continue
            person, is_new = self._upsert_person(d, history_only=False)
            created_p += int(is_new)
            rd = parse_date(d.get("requested_at"))
            month = normalize_month(d.get("month"), rd)
            detail = str(d.get("detail", "")).strip()
            sig = (person.id, t, rd, month, detail)
            if sig in existing:
                skipped += 1
                continue
            solved = str(d.get("solved", "N")).strip().upper() in ("Y", "해결됨", "해결")
            self.s.add(Request(person_id=person.id, type=t, detail=detail, requested_at=rd, month=month,
                               status="fulfilled" if solved else "open"))
            existing.add(sig)
            created_r += 1
        self.s.flush()
        return {"persons_created": created_p, "requests_created": created_r, "skipped_duplicates": skipped, "invalid_rows": invalid}

    # --- 자원 ---
    def import_resources(self, rows: list[dict]) -> dict:
        created = skipped = invalid = 0
        existing = {(r.donor_id, r.type, r.category, r.description, r.donated_at, r.qty_total, r.unit_price)
                    for r in self.s.scalars(select(Resource))}
        for raw in rows:
            d = map_row(raw, {**RESOURCE_MAP, **self.extra})
            t = normalize_type(d.get("type")) or type_of_category(str(d.get("category", "")))
            donor_name = str(d.get("donor_name", "")).strip()
            qty = to_int(d.get("qty"))
            if not t or qty <= 0:
                invalid += 1
                continue
            donor = None
            if donor_name:
                phone = str(d.get("donor_phone", "")).strip()
                dk = (donor_name, phone)
                donor = self.donors.get(dk)
                if donor is None:
                    addr = str(d.get("donor_addr", "")).strip()
                    donor = Donor(name=donor_name, phone=phone, addr=addr, district=district_from_addr(addr))
                    self.s.add(donor)
                    self.s.flush()
                    self.donors[dk] = donor
            donated = parse_date(d.get("donated_at"))
            cat = str(d.get("category", "")).strip()
            desc = str(d.get("description", "")).strip()
            price = to_int(d.get("unit_price"))
            sig = (donor.id if donor else None, t, cat, desc, donated, qty, price)
            if sig in existing:
                skipped += 1
                continue
            self.s.add(Resource(donor_id=donor.id if donor else None, type=t, category=cat, description=desc,
                                unit_price=price, qty_total=qty, donated_at=donated,
                                expires_at=parse_date(d.get("expires_at")),
                                month=normalize_month(d.get("month"), donated)))
            existing.add(sig)
            created += 1
        self.s.flush()
        return {"resources_created": created, "skipped_duplicates": skipped, "invalid_rows": invalid}

    # --- 배부 이력 ---
    def import_allocations(self, rows: list[dict]) -> dict:
        created = skipped = invalid = 0
        created_persons = 0
        linked_res = ambiguous_res = linked_req = 0
        resources_by_key: dict[tuple[str, str, str], list[Resource]] = defaultdict(list)
        donor_name_by_id = {d.id: d.name for d in self.donors.values()}
        for r in self.s.scalars(select(Resource)):
            resources_by_key[(donor_name_by_id.get(r.donor_id, ""), r.category, r.description)].append(r)
        existing = {(a.person_id, a.resource_id, a.allocate_date, a.type, a.category, a.description, a.qty)
                    for a in self.s.scalars(select(Allocation).where(Allocation.source == "import"))}
        req_by_person: dict[int, list[Request]] = defaultdict(list)
        for rq in self.s.scalars(select(Request)):
            req_by_person[rq.person_id].append(rq)

        for raw in rows:
            d = map_row(raw, {**ALLOCATION_MAP, **self.extra})
            name = str(d.get("name", "")).strip()
            t = normalize_type(d.get("type")) or type_of_category(str(d.get("category", "")))
            if not name or not t:
                invalid += 1
                continue
            person, is_new = self._upsert_person(d, history_only=True)
            created_persons += int(is_new)
            ad = parse_date(d.get("allocate_date"))
            cat = str(d.get("category", "")).strip()
            desc = str(d.get("description", "")).strip()
            donor_name = str(d.get("donor_name", "")).strip()
            qty = max(1, to_int(d.get("qty"), 1))
            price = to_int(d.get("unit_price"))

            cands = [r for r in resources_by_key.get((donor_name, cat, desc), []) if r.type == t]
            res = None
            if cands:
                # 기탁일이 배부일 이전인 것 중 가장 이른 기탁 → 없으면 첫 후보
                before = [r for r in cands if ad is None or r.donated_at is None or r.donated_at <= ad]
                res = sorted(before or cands, key=lambda r: (r.donated_at or date.max, r.id))[0]
                linked_res += 1
                if len(cands) > 1:
                    ambiguous_res += 1

            sig = (person.id, res.id if res else None, ad, t, cat, desc, qty)
            if sig in existing:
                skipped += 1
                continue

            req = None
            same = [q for q in req_by_person.get(person.id, []) if q.type == t]
            if same:
                prior = [q for q in same if q.requested_at is None or ad is None or q.requested_at <= ad]
                req = sorted(prior or same, key=lambda q: q.requested_at or date.min)[-1]
                linked_req += 1

            self.s.add(Allocation(
                resource_id=res.id if res else None, request_id=req.id if req else None, person_id=person.id,
                type=t, category=cat, description=desc, donor_name=donor_name, qty=qty, unit_price=price,
                amount=qty * price, status="delivered", source="import",
                month=normalize_month(d.get("month"), ad), allocate_date=ad, confirmed_at=datetime.now(),
            ))
            existing.add(sig)
            created += 1
        self.s.flush()
        recompute_stock(self.s)
        return {"allocations_created": created, "history_only_persons_created": created_persons,
                "skipped_duplicates": skipped, "invalid_rows": invalid,
                "resource_link": linked_res, "resource_link_ambiguous": ambiguous_res, "request_link": linked_req}


def recompute_stock(s: Session) -> None:
    """resource.qty_allocated 를 확정/배부완료 allocation 합계로 재계산 (불일치 원천 차단)."""
    recompute_resource_allocated(s)


# ---------------- 리포트 ----------------
def build_report(s: Session) -> dict[str, Any]:
    persons = list(s.scalars(select(Person)))
    by_name: dict[str, list[Person]] = defaultdict(list)
    for p in persons:
        by_name[p.name].append(p)
    same_name = [
        {"name": n, "people": [{"id": p.id, "district": p.district, "protection_class": p.protection_class,
                                "history_only": p.history_only} for p in ps]}
        for n, ps in sorted(by_name.items()) if len(ps) > 1
    ]
    resources = list(s.scalars(select(Resource)))
    allocs = list(s.scalars(select(Allocation).where(Allocation.source == "import")))
    over = [{"resource_id": r.id, "description": r.description, "qty_total": r.qty_total,
             "qty_allocated": r.qty_allocated} for r in resources if r.qty_allocated > r.qty_total]
    mismatches = []
    for r in resources:
        inferred = infer_category(r.description)
        if inferred and inferred != r.category and not r.category.endswith("_ETC"):
            mismatches.append({"resource_id": r.id, "category": r.category, "description": r.description,
                               "suggested_category": inferred})
    reqs = list(s.scalars(select(Request)))
    st = Counter(r.status for r in reqs)
    n = len(allocs)
    return {
        "totals": {"persons": len(persons), "requests": len(reqs), "resources": len(resources),
                   "donors": s.scalar(select(func.count()).select_from(Donor)) or 0,
                   "allocations": s.scalar(select(func.count()).select_from(Allocation)) or 0},
        "request_status": dict(st),
        "allocation_link": {
            "imported": n,
            "resource_linked": sum(1 for a in allocs if a.resource_id),
            "request_linked": sum(1 for a in allocs if a.request_id),
            "resource_link_rate": round(sum(1 for a in allocs if a.resource_id) / n, 3) if n else None,
        },
        "history_only_persons": sum(1 for p in persons if p.history_only),
        "same_name_candidates": same_name,
        "over_allocated_resources": over,
        "category_description_mismatch": mismatches,
    }


def covered_fields(kind: str, headers: list[str]) -> set[str]:
    """이미 알려진 헤더로 채워지는 필드. 추가 매핑이 이 필드를 덮어쓰면 실제 데이터가 사라진다."""
    return {MAPS[kind][h] for h in headers if h in MAPS[kind]}


def validate_extra_map(kind: str, extra: dict[str, str] | None, headers: list[str] | None = None) -> dict[str, str]:
    """추가 매핑 검증: 알려진 필드만, 이미 채워진 필드로는 불가, 한 필드에 열 하나만."""
    allowed = set(MAPS[kind].values())
    taken = covered_fields(kind, headers or [])
    out: dict[str, str] = {}
    for h, f in (extra or {}).items():
        if f in ("", "ignore", None):
            continue
        if f not in allowed:
            raise ValueError(f"'{h}' 을(를) 알 수 없는 필드 '{f}' 로 매핑할 수 없습니다")
        if f in taken:
            raise ValueError(f"'{h}' 을(를) '{f}' 로 매핑할 수 없습니다: 이미 다른 열이 그 항목을 채우고 있습니다")
        taken.add(f)
        out[str(h).strip()] = f
    return out


DATE_FIELDS = {"requested_at", "donated_at", "allocate_date", "expires_at", "birth_date"}
NUMBER_FIELDS = {"qty", "unit_price"}


def field_accepts(field: str, values: list[Any]) -> bool:
    """추천 매핑의 타당성: 날짜/월/숫자/성별/주민번호 필드에는 그런 값이 실제로 들어 있는 열만 허용한다(소형 모델의 엉뚱한 추천 차단)."""
    vals = [v for v in values if v not in (None, "")]
    if not vals:
        return True                                   # 값이 없으면 판단 불가 → 막지 않음
    if field in DATE_FIELDS:
        return sum(parse_date(v) is not None for v in vals) >= max(1, len(vals) // 2)
    if field == "month":
        return sum((parse_date(v) is not None) or bool(re.match(r"^\d{4}[-./]\d{1,2}", str(v).strip())) for v in vals) >= max(1, len(vals) // 2)
    if field in NUMBER_FIELDS:
        return sum(to_int(v, -1) >= 0 and bool(re.search(r"\d", str(v))) for v in vals) >= max(1, len(vals) // 2)
    if field == "gender":
        return sum(bool(normalize_gender(v)) for v in vals) >= max(1, len(vals) // 2)
    if field == "rrn":
        return sum(bool(parse_rrn(v)[1]) for v in vals) >= max(1, len(vals) // 2)
    return True


def preview_file(source: str | Path | bytes, kind: str | None = None) -> dict[str, Any]:
    """가져오기 전 미리보기: 종류 판별, 인식 못한 헤더. DB 는 건드리지 않는다."""
    headers, rows = read_sheet(source)
    kind = kind or detect_kind(headers)
    if kind not in MAPS:
        raise ValueError("엑셀 종류를 판별할 수 없습니다. (대상자/자원/배부 헤더 확인)")
    unmapped = [h for h in headers if h and h not in MAPS[kind] and h not in KNOWN_IGNORED]
    free = sorted(set(MAPS[kind].values()) - covered_fields(kind, headers))     # 이미 채워진 항목은 추천/선택에서 제외
    return {"kind": kind, "rows": len(rows), "headers": headers, "unmapped_headers": unmapped,
            "fields": [{"field": f, "label": FIELD_LABEL.get(f, f)} for f in free],
            "sample": rows[:3],
            "column_values": {h: [r.get(h) for r in rows[:20]] for h in unmapped}}


def import_file(s: Session, source: str | Path | bytes, kind: str | None = None,
                extra_map: dict[str, str] | None = None) -> dict[str, Any]:
    headers, rows = read_sheet(source)
    kind = kind or detect_kind(headers)
    if kind not in MAPS:
        raise ValueError("엑셀 종류를 판별할 수 없습니다. (대상자/자원/배부 헤더 확인)")
    extra = validate_extra_map(kind, extra_map, headers)
    unmapped = [h for h in headers if h and h not in MAPS[kind] and h not in extra and h not in KNOWN_IGNORED]
    imp = Importer(s, extra)
    fn = {"beneficiaries": imp.import_beneficiaries, "resources": imp.import_resources,
          "allocations": imp.import_allocations}[kind]
    result = fn(rows)
    return {"kind": kind, "rows": len(rows), "unmapped_headers": unmapped, "applied_mapping": extra, **result}


def import_all(s: Session, paths: dict[str, str | Path]) -> dict[str, Any]:
    """권장 순서(대상자 → 자원 → 배부)로 일괄 가져온 뒤 리포트를 반환."""
    results = {}
    for kind in ("beneficiaries", "resources", "allocations"):
        if kind in paths:
            results[kind] = import_file(s, paths[kind], kind)
    return {"results": results, "report": build_report(s)}
