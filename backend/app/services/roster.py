"""명단 제외(자격 상실·명부 누락) 분류와 복원.

- 명단 제외: 대상자를 삭제하지 않고 roster_status='dropped' 로 표시한다. 자원 연계(매칭 보드·자동 배치·
  상담 화면 후보·자격 검사)에서 빠지며, 요청·배부 이력은 그대로 남는다.
- 그 사람에게 걸려 있던 '초안' 배부(아직 확정 전 제안)는 지운다(재고가 바로 다른 사람 몫으로 돌아감).
- 이미 '확정'됐지만 아직 '배부 완료' 전인 배부는 자동으로 취소하지 않고 그대로 둔 채 목록으로 알려 준다.
  (물품이 이미 나갔을 수 있어 현장 확인 후 배부 현황에서 완료·취소를 직접 처리하게 한다.)
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Allocation, Person

ROSTER_DROPPED = "dropped"


def protection_for_class(s: Session, cls: str) -> str:
    """자격분류(수급자/차상위) → 보호구분 이름. 기준 정보에서 이름을 바꿨으면 자격분류 이름 자체를 찾아본다."""
    from ..codes import QUALIFICATION_PROTECTION
    from . import catalog

    if not cls:
        return ""
    names = catalog.protection_names(s)
    default = QUALIFICATION_PROTECTION[cls]
    return default if default in names else (cls if cls in names else default)


def apply_qualifications(s: Session, p: Person, items: list[str]) -> None:
    """자격명 목록을 저장하고 자격분류·연결 문자열을 맞춘다. 자격분류가 있으면 보호구분도 따라간다(매칭 가중치)."""
    from ..codes import canonical_qualifications, classify_qualifications, join_qualifications

    q = canonical_qualifications(items)
    p.qualifications = q
    p.qualification = join_qualifications(q)
    p.qualification_class = classify_qualifications(q)
    prot = protection_for_class(s, p.qualification_class)
    if prot:
        p.protection_class = prot


def drop_person(s: Session, p: Person, reason: str) -> dict:
    p.roster_status = ROSTER_DROPPED
    p.dropped_at = datetime.now()
    p.dropped_reason = (reason or "").strip()[:200]
    drafts = list(s.scalars(select(Allocation).where(Allocation.person_id == p.id, Allocation.status == "draft")))
    for a in drafts:
        s.delete(a)
    pending = [
        {"allocation_id": a.id, "person_id": p.id, "person_name": p.name, "description": a.description,
         "qty": a.qty, "month": a.month}
        for a in s.scalars(select(Allocation).where(Allocation.person_id == p.id, Allocation.status == "confirmed")
                           .order_by(Allocation.id))
    ]
    return {"drafts_removed": len(drafts), "pending_confirmed": pending}


def restore_person(p: Person) -> None:
    p.roster_status = ""
    p.dropped_at = None
    p.dropped_reason = ""
