"""명단 제외(자격 상실·명부 누락) 분류와 복원.

- 명단 제외: 대상자를 삭제하지 않고 roster_status='dropped' 로 표시한다. 자원 연계(매칭 보드·자동 배치·
  상담 화면 후보·자격 검사)에서 빠지며, 요청·배부 이력은 그대로 남는다.
- 그 사람에게 걸려 있던 '초안' 배부(아직 확정 전 제안)는 지운다(재고가 바로 다른 사람 몫으로 돌아감).
- 이미 '확정'됐지만 아직 '배부 완료' 전인 배부는 자동으로 취소하지 않고 그대로 둔 채 목록으로 알려 준다.
  (물품이 이미 나갔을 수 있어 현장 확인 후 배부 현황에서 완료·취소를 직접 처리하게 한다.)
- 가구 단위: 대상자는 가구주('가구주와의관계'가 '본인')뿐이다. 가구원은 가구주 아래에 종속되어 관리되며,
  가구원 앞으로 들어온 요청·배부는 가구주 앞으로 귀속시킨다(member_id 에 원래 가구원을 남긴다).
  가구주를 명단 제외·복원하면 그 가구원들도 함께 제외·복원된다.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from ..db.crypto import rrn_hash
from ..db.models import Allocation, Person, Request

ROSTER_DROPPED = "dropped"
HEAD_RELATION = "본인"


def is_member(p: Person | None) -> bool:
    """가구원(가구주가 아닌 사람)인가. 관계가 '본인'이면 가구주, 다른 관계가 적혀 있으면 가구원.
    관계가 비어 있으면 주민번호가 가구주주민번호와 다를 때만 가구원으로 본다(직접 등록한 사람은 가구주)."""
    if p is None:
        return False
    rel = (p.relation_to_head or "").strip()
    if rel:
        return rel != HEAD_RELATION
    return bool(p.rrn and p.head_rrn and p.rrn != p.head_rrn)


def head_filter() -> ColumnElement[bool]:
    """is_member 의 반대(가구주=대상자)를 SQL 조건으로."""
    return or_(
        Person.relation_to_head == HEAD_RELATION,
        and_(Person.relation_to_head == "", or_(Person.rrn_hash == "", Person.head_rrn_hash == "", Person.rrn_hash == Person.head_rrn_hash)),
    )


def member_filter() -> ColumnElement[bool]:
    return ~head_filter()


def find_head(s: Session, p: Person) -> Person | None:
    """가구원의 가구주. 가구주주민번호가 같은 사람 중 관계가 '본인'인 사람(없으면 주민번호가 가구주주민번호인 사람)."""
    if not is_member(p) or not p.head_rrn:
        return None
    hh = p.head_rrn_hash or rrn_hash(p.head_rrn)
    cands = [h for h in s.scalars(select(Person).where(Person.head_rrn_hash == hh, Person.id != p.id).order_by(Person.id))
             if not is_member(h)]
    return cands[0] if cands else s.scalar(select(Person).where(Person.rrn_hash == hh, Person.id != p.id))


def household_head(s: Session, p: Person) -> Person:
    """요청·배부를 귀속시킬 사람: 가구원이면 그 가구주, 아니면(또는 가구주를 못 찾으면) 본인."""
    return find_head(s, p) or p


def household_members(s: Session, head: Person) -> list[Person]:
    """가구주 아래 가구원(가구주 본인 제외)."""
    if is_member(head) or not head.head_rrn:
        return []
    hh = head.head_rrn_hash or rrn_hash(head.head_rrn)
    return [m for m in s.scalars(select(Person).where(Person.head_rrn_hash == hh, Person.id != head.id)
                                 .order_by(Person.birth_date, Person.id)) if is_member(m)]


def rehome_member_records(s: Session) -> dict:
    """가구원 앞으로 되어 있는 요청·배부를 가구주 앞으로 옮긴다(원래 가구원은 member_id 에 남김). 여러 번 실행해도 안전."""
    persons = list(s.scalars(select(Person)))
    heads_by_rrn: dict[str, Person] = {}
    for h in persons:
        if not is_member(h) and h.head_rrn:
            heads_by_rrn.setdefault(h.head_rrn, h)
    for h in persons:                                  # 관계 '본인'이 없으면 주민번호가 가구주주민번호인 사람
        if h.rrn and h.rrn not in heads_by_rrn:
            heads_by_rrn[h.rrn] = h
    target: dict[int, int] = {}
    for m in persons:
        if is_member(m):
            h = heads_by_rrn.get(m.head_rrn)
            if h is not None and h.id != m.id:
                target[m.id] = h.id
    moved_req = moved_alloc = 0
    if target:
        for r in s.scalars(select(Request).where(Request.person_id.in_(list(target)))):
            r.member_id = r.member_id or r.person_id
            r.person_id = target[r.person_id]
            moved_req += 1
        for a in s.scalars(select(Allocation).where(Allocation.person_id.in_(list(target)))):
            a.member_id = a.member_id or a.person_id
            a.person_id = target[a.person_id]
            moved_alloc += 1
        s.flush()
    return {"requests_moved": moved_req, "allocations_moved": moved_alloc}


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
    from . import catalog

    quals_map = catalog.qualifications_raw(s)
    q = canonical_qualifications(items, quals_map)
    p.qualifications = q
    p.qualification = join_qualifications(q)
    p.qualification_class = classify_qualifications(q, quals_map)
    prot = protection_for_class(s, p.qualification_class)
    if prot:
        p.protection_class = prot


def drop_person(s: Session, p: Person, reason: str) -> dict:
    """명단 제외. 가구주면 아직 제외되지 않은 가구원도 같은 사유로 함께 제외한다."""
    out = _drop_one(s, p, reason)
    for m in household_members(s, p):
        if m.roster_status != ROSTER_DROPPED:
            sub = _drop_one(s, m, f"가구주 명단 제외: {(reason or '').strip()}")
            out["drafts_removed"] += sub["drafts_removed"]
            out["pending_confirmed"] += sub["pending_confirmed"]
            out["members_dropped"] += 1
    return out


def _drop_one(s: Session, p: Person, reason: str) -> dict:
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
    return {"drafts_removed": len(drafts), "pending_confirmed": pending, "members_dropped": 0}


def restore_person(s: Session, p: Person) -> int:
    """복원. 가구주면 가구주와 함께 제외됐던 가구원도 복원한다. 함께 복원한 가구원 수를 돌려준다."""
    restore_one(p)
    n = 0
    for m in household_members(s, p):
        if m.roster_status == ROSTER_DROPPED and (m.dropped_reason or "").startswith("가구주 명단 제외"):
            restore_one(m)
            n += 1
    return n


def restore_one(p: Person) -> None:
    p.roster_status = ""
    p.dropped_at = None
    p.dropped_reason = ""
