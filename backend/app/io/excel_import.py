"""엑셀 가져오기 (기존 headerMap 호환) + 이관 리포트.

- 대상자 명부 시트(가구원주민등록번호 등) → person 현행화(주민번호 키로 신규 추가 + 기존 갱신, 그 밖의 열은 무시)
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
from ..codes import (
    MEDICAL_AID_TYPES, canonical_qualifications, classify_qualifications,
    join_qualifications, normalize_disability_grade, normalize_disability_type, normalize_gender,
    normalize_medical_aid, normalize_rrn, normalize_type, parse_rrn, qualification_class, split_qualifications,
    type_of_category,
)
from ..db.models import Allocation, Donor, Person, Request, Resource
from ..services import catalog, roster as roster_svc
from ..services.allocation import recompute_resource_allocated
from ..services.roster import ROSTER_DROPPED
from ..services.settings import rrn_formatter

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
# 대상자 명부(가구원 단위 현행화). 헤더는 공백을 지우고 비교한다. 여기에 없는 열은 무시한다.
ROSTER_MAP = {
    "관리행정동": "district", "자격명": "qualification", "가구원수": "household_size",
    "가구주성명": "head_name", "가구주주민번호": "head_rrn", "가구주주민등록번호": "head_rrn",
    "가구주와의관계": "relation_to_head", "가구원성명": "name",
    "가구원주민등록번호": "rrn", "가구원주민번호": "rrn",
    "주소": "address", "의료급여": "medical_aid", "장애유형": "disability_type", "장애정도": "disability_grade",
    "전화번호": "phone", "모바일번호": "mobile", "보유자격": "held_qualifications",
}
ROSTER_SIGNATURE = {"가구원주민등록번호", "가구원주민번호", "가구원성명", "가구주성명", "가구주주민번호", "가구주와의관계", "자격명"}
MAPS = {"beneficiaries": BENEFICIARY_MAP, "resources": RESOURCE_MAP, "allocations": ALLOCATION_MAP, "roster": ROSTER_MAP}
KNOWN_IGNORED = {"연번", "총액"}
ROW_KEY = "__row__"        # read_sheet 가 각 행에 붙이는 엑셀 행 번호(오류 보고용)
ROSTER_FIELD_LABEL = {
    "name": "가구원성명", "district": "관리행정동", "qualifications": "자격명", "qualification_class": "자격분류",
    "household_size": "가구원수",
    "head_name": "가구주성명", "head_rrn": "가구주주민번호", "relation_to_head": "가구주와의관계",
    "rrn": "가구원주민등록번호", "address": "주소", "medical_aid": "의료급여", "disability_type": "장애유형",
    "disability_grade": "장애정도", "phone": "전화번호", "mobile": "모바일번호", "held_qualifications": "보유자격",
    "birth_date": "생년월일", "gender": "성별", "protection_class": "보호구분",
}


class RosterConfirmError(ValueError):
    """명단 제외 확인 인원이 미리보기와 다를 때(그 사이 데이터가 바뀜)."""


def squash(h: Any) -> str:
    return re.sub(r"\s+", "", str(h or ""))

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
    sq = {squash(x) for x in headers}
    if len(ROSTER_SIGNATURE & sq) >= 2 and sq & {"가구원주민등록번호", "가구원주민번호", "가구원성명"}:
        return "roster"
    if {"배부월", "배부일"} & h or ("성명" in h and "기탁자성명" in h):
        return "allocations"
    if "기탁자성명" in h:
        return "resources"
    if {"요청유형", "세부요청내용", "해결여부"} & h:      # 성명 열 이름이 달라도 판별 가능(헤더 매핑 단계에서 보완)
        return "beneficiaries"
    return None


HEADER_SCAN_ROWS = 10


def _header_cells(row: tuple) -> list[str]:
    return [str(c).strip() if c is not None else "" for c in row]


def read_sheet(source: str | Path | bytes) -> tuple[list[str], list[dict[str, Any]]]:
    """종류를 판별할 수 있는 헤더가 있는 첫 시트·첫 헤더 행(상단 제목 줄 최대 10행 허용)을 읽는다.

    찾지 못하면 첫 시트의 첫 행을 헤더로 쓴다. 각 행 dict 에는 엑셀 행 번호가 ROW_KEY 로 붙는다.
    """
    wb = openpyxl.load_workbook(BytesIO(source) if isinstance(source, bytes) else source, data_only=True)
    chosen: tuple[list[tuple], int] | None = None
    first: list[tuple] | None = None
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if first is None:
            first = rows
        hit = next((i for i, r in enumerate(rows[:HEADER_SCAN_ROWS]) if detect_kind(_header_cells(r))), None)
        if hit is not None:
            chosen = (rows, hit)
            break
    rows, hdr = chosen if chosen else (first or [], 0)
    if not rows:
        return [], []
    headers = _header_cells(rows[hdr])
    out = []
    for n, r in enumerate(rows[hdr + 1:], start=hdr + 2):
        if all(c in (None, "") for c in r):
            continue
        row = {headers[i]: r[i] for i in range(min(len(headers), len(r))) if headers[i]}
        row[ROW_KEY] = n
        out.append(row)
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
        everyone = list(s.scalars(select(Person).order_by(Person.id)))
        self.persons: dict[tuple[str, str, str], Person] = {(p.name, p.district, p.protection_class): p for p in everyone}
        self.donors: dict[tuple[str, str], Donor] = {(d.name, d.phone): d for d in s.scalars(select(Donor))}
        self.by_rrn: dict[str, Person] = {p.rrn: p for p in everyone if p.rrn}
        self.everyone = everyone
        self.qualifications_map = catalog.qualifications_raw(s)
        self.disability_types = catalog.disability_types_raw(s)
        self.disability_grades = catalog.disability_grades_raw(s)

    def _upsert_person(self, d: dict[str, Any], *, history_only: bool = False) -> tuple[Person, bool]:
        """주민번호(완전한 13자리)가 명부에 있으면 그 사람, 아니면 (성명, 행정동, 보호구분)으로 조회·생성하고
        비어 있는 생년월일/성별을 보강."""
        name = str(d.get("name", "")).strip()
        dist = str(d.get("district", "")).strip()
        prot = str(d.get("protection_class", "일반")).strip() or "일반"
        key = (name, dist, prot)
        rrn_bd, rrn_gender = parse_rrn(d.get("rrn"))
        bd = (parse_date(d.get("birth_date")) if not history_only else None) or rrn_bd
        gender = normalize_gender(d.get("gender")) or rrn_gender
        person = self.by_rrn.get(normalize_rrn(d.get("rrn"))) or self.persons.get(key)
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

    def _to_head(self, person: Person) -> tuple[Person, int | None]:
        """가구원이면 (가구주, 원래 가구원 id), 아니면 (본인, None). 가구원 앞 요청·배부는 가구주에게 귀속."""
        head = roster_svc.household_head(self.s, person)
        return (head, person.id) if head.id != person.id else (person, None)

    # --- 대상자 ---
    def import_beneficiaries(self, rows: list[dict]) -> dict:
        created_p = created_r = skipped = invalid = 0
        existing = {(r.person_id, r.type, r.requested_at, r.month, r.detail) for r in self.s.scalars(select(Request))}
        for raw in rows:
            d = map_row(raw, {**BENEFICIARY_MAP, **self.extra})
            name = str(d.get("name", "")).strip()
            t = catalog.normalize_type(self.s, d.get("type"))
            if not name or not t:
                invalid += 1
                continue
            person, is_new = self._upsert_person(d, history_only=False)
            created_p += int(is_new)
            person, member_id = self._to_head(person)
            rd = parse_date(d.get("requested_at"))
            month = normalize_month(d.get("month"), rd)
            detail = str(d.get("detail", "")).strip()
            sig = (person.id, t, rd, month, detail)
            if sig in existing:
                skipped += 1
                continue
            solved = str(d.get("solved", "N")).strip().upper() in ("Y", "해결됨", "해결")
            self.s.add(Request(person_id=person.id, member_id=member_id, type=t, detail=detail, requested_at=rd, month=month,
                               status="fulfilled" if solved else "open"))
            existing.add(sig)
            created_r += 1
        self.s.flush()
        return {"persons_created": created_p, "requests_created": created_r, "skipped_duplicates": skipped, "invalid_rows": invalid}

    # --- 대상자 명부(현행화) ---
    def _legacy_match(self, name: str, district: str, bd: date | None, gender: str) -> Person | None:
        """주민번호 없이 등록된 기존 대상자(요청 엑셀·직접 등록) 중 같은 사람으로 볼 수 있는 단 한 명."""
        cands = [p for p in self.everyone if not p.rrn and p.name == name
                 and (p.birth_date is None or bd is None or p.birth_date == bd)
                 and (not p.gender or not gender or p.gender == gender)]
        if len(cands) > 1 and bd is not None:
            exact = [p for p in cands if p.birth_date == bd]
            cands = exact or cands
        if len(cands) > 1 and district:
            cands = [p for p in cands if p.district == district]
        return cands[0] if len(cands) == 1 else None

    def _parse_roster_row(self, raw: dict, warnings: list[dict]) -> tuple[str, str, dict[str, Any]] | str:
        """명부 한 행 → (주민번호, 성명, 반영할 값) 또는 오류 사유 문자열."""
        rown = raw.get(ROW_KEY)
        present: dict[str, Any] = {}
        for h, v in raw.items():
            f = ROSTER_MAP.get(squash(h))
            if f and f not in present:
                present[f] = v
        name = str(present.get("name") or "").strip()
        rrn = normalize_rrn(present.get("rrn"))
        if not name:
            return "가구원성명이 비어 있습니다"
        if not rrn:
            return "가구원주민등록번호가 없거나 형식이 올바르지 않습니다(13자리, 마스킹 불가)"
        vals: dict[str, Any] = {"name": name}
        for f in ("district", "head_name", "relation_to_head", "address", "phone", "mobile",
                  "held_qualifications"):
            if f in present:
                vals[f] = str(present[f] if present[f] is not None else "").strip()
        if "medical_aid" in present:
            ma = normalize_medical_aid(present["medical_aid"])
            if ma and ma not in MEDICAL_AID_TYPES:
                warnings.append({"row": rown, "reason": f"알 수 없는 의료급여 '{ma}' (그대로 저장)"})
            vals["medical_aid"] = ma
        if not vals.get("district"):
            vals.pop("district", None)
        if "household_size" in present:
            n = to_int(present["household_size"], -1)
            vals["household_size"] = n if n > 0 else None
            if present["household_size"] not in (None, "") and n <= 0:
                warnings.append({"row": rown, "reason": "가구원수가 숫자가 아니어서 비웠습니다"})
        if "head_rrn" in present:
            hr = normalize_rrn(present["head_rrn"])
            if present["head_rrn"] not in (None, "") and not hr:
                warnings.append({"row": rown, "reason": "가구주주민번호 형식이 올바르지 않아 비웠습니다"})
            vals["head_rrn"] = hr
        if "qualification" in present:                    # 한 칸에 여러 자격명(쉼표·슬래시·가운뎃점·줄바꿈) 허용
            items = split_qualifications(present["qualification"], self.qualifications_map)
            for q in items:
                if not qualification_class(q, self.qualifications_map):
                    warnings.append({"row": rown, "reason": f"알 수 없는 자격명 '{q}' (그대로 저장)"})
            vals["qualifications"] = items
        if "disability_type" in present:
            t = normalize_disability_type(present["disability_type"], self.disability_types)
            if t and t not in self.disability_types:
                warnings.append({"row": rown, "reason": f"알 수 없는 장애유형 '{t}' (그대로 저장)"})
            vals["disability_type"] = t
        if "disability_grade" in present:
            g = normalize_disability_grade(present["disability_grade"], self.disability_grades)
            if g and g not in self.disability_grades:
                warnings.append({"row": rown, "reason": f"알 수 없는 장애정도 '{g}' (그대로 저장)"})
            vals["disability_grade"] = g
        bd, gender = parse_rrn(rrn)
        if bd is not None:
            vals["birth_date"], vals["birth_year"] = bd, bd.year
        if gender:
            vals["gender"] = gender
        vals["rrn"] = rrn
        return rrn, name, vals

    def _finish_roster_vals(self, vals: dict[str, Any], rown: Any, warnings: list[dict]) -> None:
        """행 합치기가 끝난 뒤 자격명 목록을 정렬하고 자격분류·보호구분을 정한다. 보유자격은 별도 항목이라 여기서 보지 않는다."""
        if "qualifications" in vals:
            q = canonical_qualifications(vals["qualifications"], self.qualifications_map)
            vals["qualifications"] = q
            vals["qualification"] = join_qualifications(q)
            vals["qualification_class"] = classify_qualifications(q, self.qualifications_map)
            prot = roster_svc.protection_for_class(self.s, vals["qualification_class"])
            if prot:
                vals["protection_class"] = prot

    def plan_roster(self, rows: list[dict]) -> dict:
        """DB 를 바꾸지 않고 명부 파일과 현재 대상자를 비교한다(추가·변경·복원·변경 없음·없어짐)."""
        errors: list[dict] = []
        warnings: list[dict] = []
        entries: dict[str, dict] = {}            # rrn → {row, vals, person, linked}
        claimed: set[int] = set()                # 주민번호 없는 기존 대상자를 두 행이 함께 가져가지 않게
        dup = 0
        for raw in rows:
            rown = raw.get(ROW_KEY)
            parsed = self._parse_roster_row(raw, warnings)
            if isinstance(parsed, str):
                errors.append({"row": rown, "reason": parsed})
                continue
            rrn, name, vals = parsed
            if rrn in entries:                            # 같은 사람이 자격명별로 여러 행 → 자격명은 합치고 나머지는 뒤 행 값
                dup += 1
                prev = entries[rrn]["vals"]
                merged = {**prev, **{k: v for k, v in vals.items() if v not in (None, "") or k not in prev}}
                if "qualifications" in prev or "qualifications" in vals:
                    merged["qualifications"] = [*prev.get("qualifications", []), *vals.get("qualifications", [])]
                warnings.append({"row": rown, "reason": f"{entries[rrn]['row']}행과 같은 가구원주민등록번호 — 자격명은 합치고 나머지 항목은 뒤 행 값으로 반영"})
                entries[rrn].update(row=rown, vals=merged)
                continue
            person = self.by_rrn.get(rrn)
            linked = False
            if person is None:
                cand = self._legacy_match(name, vals.get("district", ""), vals.get("birth_date"), vals.get("gender", ""))
                if cand is not None and cand.id not in claimed:
                    person, linked = cand, True
                    claimed.add(cand.id)
            entries[rrn] = {"row": rown, "vals": vals, "person": person, "linked": linked}

        for e in entries.values():
            self._finish_roster_vals(e["vals"], e["row"], warnings)
        file_districts = {e["vals"]["district"] for e in entries.values() if e["vals"].get("district")}
        missing = [p for p in self.everyone if p.rrn and p.roster_status != ROSTER_DROPPED and p.rrn not in entries]
        return {"entries": entries, "errors": errors, "warnings": warnings, "duplicates": dup,
                "file_districts": file_districts, "missing": missing}

    @staticmethod
    def _changes(person: Person, vals: dict[str, Any], show_rrn) -> list[dict]:
        out = []
        for k, v in vals.items():
            if k in ("birth_year", "qualification"):     # qualification 은 목록(qualifications)의 복사본
                continue
            old = getattr(person, k)
            if (old or None) == (v or None):         # '' 와 None 은 같은 값으로 본다
                continue
            if k == "qualifications":                    # 자격명은 순서와 무관하게 '집합'이 달라졌을 때만 변경
                if set(old or []) == set(v or []):
                    continue
                b, a = join_qualifications(old), join_qualifications(v)
            elif k in ("rrn", "head_rrn"):
                b, a = show_rrn(old), show_rrn(v)
            elif k == "birth_date":
                b, a = (old.isoformat() if old else ""), (v.isoformat() if v else "")
            else:
                b, a = ("" if old is None else str(old)), ("" if v is None else str(v))
            out.append({"field": k, "label": ROSTER_FIELD_LABEL.get(k, k), "before": b, "after": a})
        return out

    def _pending(self, person_ids: list[int]) -> dict[int, dict[str, int]]:
        out: dict[int, dict[str, int]] = defaultdict(lambda: {"open_requests": 0, "drafts": 0, "confirmed": 0})
        if not person_ids:
            return out
        for pid, st in self.s.execute(select(Request.person_id, Request.status).where(Request.person_id.in_(person_ids))):
            if st in ("open", "matched"):
                out[pid]["open_requests"] += 1
        for pid, st in self.s.execute(select(Allocation.person_id, Allocation.status).where(Allocation.person_id.in_(person_ids))):
            if st == "draft":
                out[pid]["drafts"] += 1
            elif st == "confirmed":
                out[pid]["confirmed"] += 1
        return out

    def roster_report(self, plan: dict) -> dict:
        """비교 결과를 화면용으로 정리(주민번호 표시는 mask_rrn 설정을 따른다)."""
        added, changed, restored, unchanged = [], [], [], 0
        show_rrn = rrn_formatter(self.s)
        for rrn, e in plan["entries"].items():
            p, vals = e["person"], e["vals"]
            if p is None:
                added.append({"row": e["row"], "name": vals["name"], "rrn_display": show_rrn(rrn),
                              "district": vals.get("district", ""), "qualification": vals.get("qualification", "")})
                continue
            ch = self._changes(p, vals, show_rrn)
            item = {"person_id": p.id, "row": e["row"], "name": vals["name"], "rrn_display": show_rrn(rrn),
                    "linked_existing": e["linked"], "changes": ch}
            if p.roster_status == ROSTER_DROPPED:
                restored.append({**item, "dropped_reason": p.dropped_reason or ""})
            elif ch:
                changed.append(item)
            else:
                unchanged += 1
        miss = plan["missing"]
        pend = self._pending([p.id for p in miss])
        fd = plan["file_districts"]
        missing = [{"person_id": p.id, "name": p.name, "rrn_display": show_rrn(p.rrn), "district": p.district,
                    "qualification": p.qualification or "", "in_file_district": bool(fd) and p.district in fd,
                    **pend[p.id]} for p in miss]
        active = sum(1 for p in self.everyone if p.rrn and p.roster_status != ROSTER_DROPPED)
        in_d = sum(1 for m in missing if m["in_file_district"])
        return {
            "added": len(added), "updated": len(changed), "restored": len(restored), "unchanged": unchanged,
            "skipped": len(plan["errors"]), "linked_existing": sum(1 for e in plan["entries"].values() if e["linked"]),
            "duplicates_in_file": plan["duplicates"], "missing": len(missing),
            "added_list": added[:1000], "changed_list": changed[:1000], "restored_list": restored[:1000],
            "missing_list": missing[:2000], "errors": plan["errors"][:500], "warnings": plan["warnings"][:500],
            "safeguard": {
                "active_roster": active, "missing_all": len(missing), "missing_in_file_districts": in_d,
                "file_districts": sorted(fd), "has_district_column": bool(fd),
                "missing_ratio": round(len(missing) / active, 3) if active else 0.0,
                # 기존 명부의 30% 이상(5명 이상)이 빠지면 일부 시트만 올린 것일 수 있다 → 화면에서 기본값을 '분류 안 함'으로
                "large_drop": active > 0 and len(missing) >= 5 and len(missing) / active >= 0.3,
            },
        }

    def import_roster(self, rows: list[dict], drop_scope: str = "none", expected_missing: int | None = None) -> dict:
        """명부 현행화. 추가·변경은 바로 반영하고, 명단 제외였던 사람이 다시 나오면 자동 복원한다.
        파일에서 없어진 사람은 drop_scope 로 확인받은 경우에만 '명단 제외'로 분류한다(삭제하지 않음).

        drop_scope: none(알리기만) | districts(파일에 있는 관리행정동 소속만) | all
        expected_missing: 미리보기에서 사용자가 본 분류 대상 인원. 다르면 RosterConfirmError(그 사이 데이터가 바뀜).
        """
        if drop_scope not in ("none", "districts", "all"):
            raise ValueError("drop_scope 는 none|districts|all 중 하나")
        plan = self.plan_roster(rows)
        report = self.roster_report(plan)
        targets = []
        if drop_scope != "none":
            targets = [p for p in plan["missing"]
                       if drop_scope == "all" or (plan["file_districts"] and p.district in plan["file_districts"])]
            if expected_missing is None or expected_missing != len(targets):
                raise RosterConfirmError(
                    f"명단 제외 대상이 미리보기({expected_missing})와 다릅니다({len(targets)}명). 다시 미리보기 후 확인하세요")

        for rrn, e in plan["entries"].items():
            p, vals = e["person"], dict(e["vals"])
            if p is None:
                p = Person(name=vals["name"], district=vals.get("district", ""),
                           protection_class=vals.get("protection_class") or "일반", rrn=rrn)
                self.s.add(p)
                self.everyone.append(p)
            elif p.roster_status == ROSTER_DROPPED:
                roster_svc.restore_one(p)
            vals["history_only"] = False
            for k, v in vals.items():
                if k == "qualifications" and set(getattr(p, k) or []) == set(v):
                    continue
                if getattr(p, k) != v:
                    setattr(p, k, v)
            self.by_rrn[rrn] = p
        self.s.flush()
        moved = roster_svc.rehome_member_records(self.s)   # 명부로 가구원이 된 사람의 요청·배부를 가구주에게

        reason = f"명부 엑셀에서 빠짐 ({datetime.now():%Y-%m-%d} 업로드)"
        pending_confirmed: list[dict] = []
        drafts_removed = 0
        for p in targets:
            if p.roster_status == ROSTER_DROPPED:      # 앞서 가구주와 함께 제외된 가구원
                continue
            out = roster_svc.drop_person(self.s, p, reason)
            drafts_removed += out["drafts_removed"]
            pending_confirmed += out["pending_confirmed"]
        self.s.flush()
        return {**report, **moved, "dropped": len(targets), "drop_scope": drop_scope, "drafts_removed": drafts_removed,
                "pending_confirmed": pending_confirmed}

    # --- 자원 ---
    def import_resources(self, rows: list[dict]) -> dict:
        created = skipped = invalid = 0
        existing = {(r.donor_id, r.type, r.category, r.description, r.donated_at, r.qty_total, r.unit_price)
                    for r in self.s.scalars(select(Resource))}
        for raw in rows:
            d = map_row(raw, {**RESOURCE_MAP, **self.extra})
            t = catalog.normalize_type(self.s, d.get("type")) or catalog.type_of_category(self.s, str(d.get("category", "")))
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
            t = catalog.normalize_type(self.s, d.get("type")) or catalog.type_of_category(self.s, str(d.get("category", "")))
            if not name or not t:
                invalid += 1
                continue
            person, is_new = self._upsert_person(d, history_only=True)
            created_persons += int(is_new)
            person, member_id = self._to_head(person)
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
                member_id=member_id,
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


def roster_ignored(headers: list[str]) -> list[str]:
    return [h for h in headers if h and squash(h) not in ROSTER_MAP]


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


def _require_rrn_column(headers: list[str]) -> None:
    if not any(ROSTER_MAP.get(squash(h)) == "rrn" for h in headers):
        raise ValueError("대상자 명부에 '가구원주민등록번호' 열이 없습니다")


def preview_file(source: str | Path | bytes, kind: str | None = None, s: Session | None = None) -> dict[str, Any]:
    """가져오기 전 미리보기: 종류 판별, 인식 못한 헤더. DB 는 건드리지 않는다.
    대상자 명부이고 세션이 주어지면 현재 대상자와 비교한 결과(추가·변경·복원·없어짐)도 돌려준다."""
    headers, rows = read_sheet(source)
    kind = kind or detect_kind(headers)
    if kind not in MAPS:
        raise ValueError("엑셀 종류를 판별할 수 없습니다. (대상자/자원/배부 헤더 확인)")
    sample = [{k: v for k, v in r.items() if k != ROW_KEY} for r in rows[:3]]
    if kind == "roster":                        # 명부는 정해진 열만 읽고 나머지는 묻지 않고 무시한다
        _require_rrn_column(headers)
        out = {"kind": kind, "rows": len(rows), "headers": headers, "unmapped_headers": [],
               "ignored_headers": roster_ignored(headers), "fields": [], "sample": sample, "column_values": {}}
        if s is not None:
            show_rrn = rrn_formatter(s)          # 미리보기 샘플 행의 주민번호 열도 설정을 따른다
            out["sample"] = [{k: show_rrn(v) if ROSTER_MAP.get(squash(k)) in ("rrn", "head_rrn") else v for k, v in r.items()}
                             for r in sample]
            imp = Importer(s)
            out["diff"] = imp.roster_report(imp.plan_roster(rows))
        return out
    unmapped = [h for h in headers if h and h not in MAPS[kind] and h not in KNOWN_IGNORED]
    free = sorted(set(MAPS[kind].values()) - covered_fields(kind, headers))     # 이미 채워진 항목은 추천/선택에서 제외
    return {"kind": kind, "rows": len(rows), "headers": headers, "unmapped_headers": unmapped,
            "fields": [{"field": f, "label": FIELD_LABEL.get(f, f)} for f in free],
            "sample": sample,
            "column_values": {h: [r.get(h) for r in rows[:20]] for h in unmapped}}


def import_file(s: Session, source: str | Path | bytes, kind: str | None = None,
                extra_map: dict[str, str] | None = None, *, drop_scope: str = "none",
                expected_missing: int | None = None) -> dict[str, Any]:
    """drop_scope/expected_missing 은 대상자 명부에만 쓰인다(Importer.import_roster 참고). 기본은 '알리기만'."""
    headers, rows = read_sheet(source)
    kind = kind or detect_kind(headers)
    if kind not in MAPS:
        raise ValueError("엑셀 종류를 판별할 수 없습니다. (대상자/자원/배부 헤더 확인)")
    if kind == "roster":
        _require_rrn_column(headers)
        result = Importer(s).import_roster(rows, drop_scope=drop_scope, expected_missing=expected_missing)
        return {"kind": kind, "rows": len(rows), "unmapped_headers": [], "ignored_headers": roster_ignored(headers),
                "applied_mapping": {}, **result}
    extra = validate_extra_map(kind, extra_map, headers)
    unmapped = [h for h in headers if h and h not in MAPS[kind] and h not in extra and h not in KNOWN_IGNORED]
    imp = Importer(s, extra)
    fn = {"beneficiaries": imp.import_beneficiaries, "resources": imp.import_resources,
          "allocations": imp.import_allocations}[kind]
    result = fn(rows)
    return {"kind": kind, "rows": len(rows), "unmapped_headers": unmapped, "applied_mapping": extra, **result}


def import_all(s: Session, paths: dict[str, str | Path]) -> dict[str, Any]:
    """권장 순서(대상자 명부 → 대상자 요청 → 자원 → 배부)로 일괄 가져온 뒤 리포트를 반환."""
    results = {}
    for kind in ("roster", "beneficiaries", "resources", "allocations"):
        if kind in paths:
            results[kind] = import_file(s, paths[kind], kind)
    return {"results": results, "report": build_report(s)}
