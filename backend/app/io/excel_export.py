"""엑셀 내보내기. 헤더는 가져오기 형식(legacy)과 동일해서 다시 가져올 수 있다."""
from __future__ import annotations

from io import BytesIO

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Allocation, Person, Request, Resource
from ..services import catalog

HEADERS = {
    "beneficiaries": ["연번", "요청월", "요청일", "성명", "성별", "생년월일", "보호구분", "행정동", "요청유형", "세부요청내용", "해결여부"],
    "resources": ["연번", "기탁월", "기탁일", "기탁자성명", "기탁자주소", "기탁자연락처", "자원유형", "자원분류", "자원내용", "단가", "수량", "총액", "유통기한"],
    "allocations": ["연번", "배부월", "배부일", "성명", "보호구분", "행정동", "자원유형", "자원분류", "자원내용", "단가", "수량", "총액", "기탁자성명"],
    "distribution": ["번호", "성명", "성별", "행정동", "보호구분", "자원유형", "자원내용", "수량", "수령 확인(서명)"],
}


def _iso(d) -> str:
    return d.isoformat() if d else ""


def _safe_cell(v):
    """엑셀 수식 인젝션(=, +, -, @, 탭/개행으로 시작하는 문자열) 무력화."""
    if isinstance(v, str) and v and v[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def rows_for(s: Session, kind: str, month: str | None = None) -> list[list]:
    type_names = catalog.type_names(s)
    out: list[list] = []
    if kind == "beneficiaries":
        q = select(Request, Person).join(Person, Person.id == Request.person_id).order_by(Request.id)
        for i, (r, p) in enumerate(s.execute(q), 1):
            out.append([i, r.month, _iso(r.requested_at), p.name, p.gender or "", _iso(p.birth_date), p.protection_class, p.district,
                        type_names.get(r.type, r.type), r.detail, "Y" if r.status in ("fulfilled", "closed") else "N"])
    elif kind == "resources":
        for i, r in enumerate(s.scalars(select(Resource).order_by(Resource.id)), 1):
            d = r.donor
            out.append([i, r.month, _iso(r.donated_at), d.name if d else "", d.addr if d else "", d.phone if d else "",
                        type_names.get(r.type, r.type), r.category, r.description, r.unit_price, r.qty_total,
                        r.unit_price * r.qty_total, _iso(r.expires_at)])
    elif kind in ("allocations", "distribution"):
        q = select(Allocation, Person).join(Person, Person.id == Allocation.person_id).where(
            Allocation.status.in_(("confirmed", "delivered"))).order_by(Allocation.id)
        if month:
            q = q.where(Allocation.month == month)
        for i, (a, p) in enumerate(s.execute(q), 1):
            if kind == "allocations":
                out.append([i, a.month, _iso(a.allocate_date), p.name, p.protection_class, p.district, type_names.get(a.type, a.type),
                            a.category, a.description, a.unit_price, a.qty, a.amount, a.donor_name])
            else:
                out.append([i, p.name, p.gender or "", p.district, p.protection_class, type_names.get(a.type, a.type), a.description, a.qty, ""])
    else:
        raise ValueError(f"알 수 없는 종류: {kind}")
    return out


def build_workbook(s: Session, kinds: list[str], month: str | None = None) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    titles = {"beneficiaries": "대상자", "resources": "자원", "allocations": "배부현황", "distribution": "배부명단"}
    for kind in kinds:
        ws = wb.create_sheet(titles[kind])
        ws.append(HEADERS[kind])
        for r in rows_for(s, kind, month):
            ws.append([_safe_cell(v) for v in r])
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="EDE7DA")
            c.alignment = Alignment(horizontal="center")
        for i, h in enumerate(HEADERS[kind], 1):
            width = max(len(str(h)), *(len(str(row[i - 1])) for row in ws.iter_rows(min_row=2, values_only=True))) if ws.max_row > 1 else len(str(h))
            ws.column_dimensions[get_column_letter(i)].width = min(40, width * 1.6 + 2)
        ws.freeze_panes = "A2"
        if kind == "distribution":
            ws.page_setup.orientation = "landscape"
            ws.print_title_rows = "1:1"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
