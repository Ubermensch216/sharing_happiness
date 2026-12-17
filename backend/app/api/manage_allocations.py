"""배부 현황 조회 API."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db.models import Allocation, Person
from . import serializers as ser
from .deps import get_db
from .manage_common import apply_sort, filter_csv, label_expr, page_out

router = APIRouter()

_ALLOC_STATUS_LABELS = {"draft": "초안", "confirmed": "확정", "delivered": "배부완료", "cancelled": "취소"}
_ALLOC_SOURCE_LABELS = {"manual": "수동 배정", "ai": "AI 자동", "ai_modified": "AI 수정", "import": "엑셀 이관"}


@router.get("/allocations")
def allocations_list(status: str = "", month: str = "", person_id: int | None = None, resource_id: int | None = None, type: str = "",
                     q: str = "", sort: str = "", order: str = "asc", page: int = 1, size: int = 50,
                     db: Session = Depends(get_db)):
    stmt = select(Allocation, Person).join(Person, Person.id == Allocation.person_id)
    stmt = filter_csv(stmt, Allocation.status, status)
    if month:
        stmt = stmt.where(Allocation.month == month)
    if person_id:
        stmt = stmt.where(Allocation.person_id == person_id)
    if resource_id:
        stmt = stmt.where(Allocation.resource_id == resource_id)
    if type:
        stmt = stmt.where(Allocation.type == type)
    if q:
        stmt = stmt.where(or_(Person.name.contains(q), Allocation.description.contains(q)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    stmt = apply_sort(stmt, sort, order, {
        "month": Allocation.month, "person_name": Person.name, "description": Allocation.description,
        "qty": Allocation.qty, "amount": Allocation.amount,
        "status": label_expr(Allocation.status, _ALLOC_STATUS_LABELS),
        "source": label_expr(Allocation.source, _ALLOC_SOURCE_LABELS), "score": Allocation.score,
        "date": Allocation.allocate_date,
    }, Allocation.id.desc())
    rows = db.execute(stmt.offset((page - 1) * size).limit(size)).all()
    return page_out(total, [ser.allocation_out(a, p) for a, p in rows], page, size)
