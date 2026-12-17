"""매칭 컨텍스트: 한 번의 쿼리로 이력·초안·재고를 사전 집계해 N+1 을 제거한다."""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..ai.vectors import Vector, from_blob
from ..db.models import Allocation, Donor, Person, Request, Resource
from ..services.roster import ROSTER_DROPPED
from ..services.settings import get_settings

ACTIVE = ("draft", "confirmed", "delivered")
DONE = ("confirmed", "delivered")


def is_dropped(p: Person | None) -> bool:
    return p is not None and p.roster_status == ROSTER_DROPPED


def is_member(p: Person | None) -> bool:
    from ..services.roster import is_member as _is_member

    return _is_member(p)


def months_between(d1: date, d2: date) -> int:
    """d1 → d2 의 경과 개월(일자 보정). legacy monthsBetween 과 같은 의미."""
    m = (d2.year - d1.year) * 12 + (d2.month - d1.month)
    if d2.day < d1.day:
        m -= 1
    return m


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def alloc_date(a: Allocation) -> date | None:
    if a.allocate_date:
        return a.allocate_date
    if a.confirmed_at:
        return a.confirmed_at.date()
    if a.month:
        try:
            return date.fromisoformat(a.month + "-01")
        except ValueError:
            return None
    return None


@dataclass
class MatchContext:
    month: str
    today: date
    settings: dict
    persons: dict[int, Person]
    requests: dict[int, Request]          # 미해결 요청(status=open|matched)
    resources: dict[int, Resource]
    donors: dict[int, Donor]
    # 사람별 확정/배부완료 이력 [(type, date|None, amount)]
    done_hist: dict[int, list[tuple[str, date | None, int]]] = field(default_factory=dict)
    # 사람별 활성(초안+확정) 건수: (person, month)
    month_count: dict[tuple[int, str], int] = field(default_factory=dict)
    draft_by_person_type: dict[tuple[int, str], int] = field(default_factory=dict)
    draft_by_request: dict[int, int] = field(default_factory=dict)
    draft_qty_by_resource: dict[int, int] = field(default_factory=dict)
    amount_12m: dict[int, float] = field(default_factory=dict)
    count_12m: dict[int, int] = field(default_factory=dict)
    mean_amount: float = 0.0
    mean_count: float = 0.0
    adjacency: set[frozenset] = field(default_factory=set)
    req_vec: dict[int, Vector] = field(default_factory=dict)
    res_vec: dict[int, Vector] = field(default_factory=dict)

    # ---- 구성 ----
    @classmethod
    def build(cls, s: Session, month: str | None = None, today: date | None = None,
              settings: dict | None = None, with_vectors: bool = True,
              exclude_alloc_ids: set[int] | None = None) -> MatchContext:
        today = today or config.today()
        month = month or today.strftime("%Y-%m")
        settings = settings or get_settings(s)
        exclude_alloc_ids = exclude_alloc_ids or set()
        persons = {p.id: p for p in s.scalars(select(Person))}
        # 명단 제외 대상자의 요청은 자원 연계(보드·자동 배치·후보·대시보드)에서 뺀다. 요청 자체는 그대로 보존.
        requests = {r.id: r for r in s.scalars(select(Request).where(Request.status.in_(("open", "matched"))))
                    if not is_dropped(persons.get(r.person_id))}
        resources = {r.id: r for r in s.scalars(select(Resource))}
        donors = {d.id: d for d in s.scalars(select(Donor))}
        ctx = cls(month=month, today=today, settings=settings, persons=persons, requests=requests,
                  resources=resources, donors=donors)
        ctx.adjacency = {frozenset(p) for p in settings.get("district_adjacency", []) if len(p) == 2}

        done_hist: dict[int, list] = defaultdict(list)
        cutoff = date(today.year - 1, today.month, 1)
        a12: dict[int, float] = defaultdict(float)
        c12: dict[int, int] = defaultdict(int)
        for a in s.scalars(select(Allocation).where(Allocation.status.in_(ACTIVE))):
            if a.id in exclude_alloc_ids:
                continue
            d = alloc_date(a)
            ctx.month_count[(a.person_id, a.month)] = ctx.month_count.get((a.person_id, a.month), 0) + 1
            if a.status in DONE:
                done_hist[a.person_id].append((a.type, d, a.amount))
            else:  # draft
                k = (a.person_id, a.type)
                ctx.draft_by_person_type[k] = ctx.draft_by_person_type.get(k, 0) + 1
                if a.request_id:
                    ctx.draft_by_request[a.request_id] = ctx.draft_by_request.get(a.request_id, 0) + 1
                if a.resource_id:
                    ctx.draft_qty_by_resource[a.resource_id] = ctx.draft_qty_by_resource.get(a.resource_id, 0) + a.qty
            if d is None or d >= cutoff:
                a12[a.person_id] += a.amount
                c12[a.person_id] += 1
        ctx.done_hist = done_hist
        ctx.amount_12m, ctx.count_12m = dict(a12), dict(c12)
        pids = {r.person_id for r in requests.values()} or set(persons)
        if pids:
            n = len(pids)
            ctx.mean_amount = sum(a12.get(p, 0.0) for p in pids) / n
            ctx.mean_count = sum(c12.get(p, 0) for p in pids) / n
        if with_vectors:
            for rid, r in requests.items():
                v = from_blob(r.embedding)
                if v is not None:
                    ctx.req_vec[rid] = v
            for rid, r in resources.items():
                v = from_blob(r.embedding)
                if v is not None:
                    ctx.res_vec[rid] = v
        return ctx

    @classmethod
    def for_person(cls, s: Session, person: Person, month: str | None = None,
                   today: date | None = None, settings: dict | None = None) -> MatchContext:
        """단건 대상자 요약용 경량 컨텍스트: 전체 테이블을 읽지 않고 해당 대상자의 이력·요청만 조회한다."""
        today = today or config.today()
        month = month or today.strftime("%Y-%m")
        settings = settings or get_settings(s)
        reqs = {}
        if not is_dropped(person):
            reqs = {r.id: r for r in s.scalars(
                select(Request).where(Request.person_id == person.id, Request.status.in_(("open", "matched"))))}
        ctx = cls(month=month, today=today, settings=settings, persons={person.id: person},
                  requests=reqs, resources={}, donors={})
        done_hist: dict[int, list] = defaultdict(list)
        cutoff = date(today.year - 1, today.month, 1)
        a12 = 0.0
        c12 = 0
        for a in s.scalars(select(Allocation).where(Allocation.person_id == person.id, Allocation.status.in_(ACTIVE))):
            d = alloc_date(a)
            ctx.month_count[(a.person_id, a.month)] = ctx.month_count.get((a.person_id, a.month), 0) + 1
            if a.status in DONE:
                done_hist[a.person_id].append((a.type, d, a.amount))
            else:
                k = (a.person_id, a.type)
                ctx.draft_by_person_type[k] = ctx.draft_by_person_type.get(k, 0) + 1
                if a.request_id:
                    ctx.draft_by_request[a.request_id] = ctx.draft_by_request.get(a.request_id, 0) + 1
            if d is None or d >= cutoff:
                a12 += a.amount
                c12 += 1
        ctx.done_hist = done_hist
        ctx.amount_12m = {person.id: a12} if a12 else {}
        ctx.count_12m = {person.id: c12} if c12 else {}
        return ctx

    # ---- 조회 헬퍼 ----
    def stock_left(self, resource_id: int) -> int:
        r = self.resources[resource_id]
        return max(0, r.qty_total - r.qty_allocated - self.draft_qty_by_resource.get(resource_id, 0))

    def person_month_count(self, person_id: int) -> int:
        return self.month_count.get((person_id, self.month), 0)

    def add_draft(self, person_id: int, type_code: str, request_id: int | None, resource_id: int, qty: int = 1) -> None:
        """초안을 메모리 컨텍스트에 반영(자동 배치 중 제약 즉시 갱신용)."""
        self.month_count[(person_id, self.month)] = self.person_month_count(person_id) + 1
        k = (person_id, type_code)
        self.draft_by_person_type[k] = self.draft_by_person_type.get(k, 0) + 1
        if request_id:
            self.draft_by_request[request_id] = self.draft_by_request.get(request_id, 0) + 1
        self.draft_qty_by_resource[resource_id] = self.draft_qty_by_resource.get(resource_id, 0) + qty

    def add_done(self, person_id: int, type_code: str, when: date, amount: int, resource_id: int | None,
                 qty: int, month: str) -> None:
        """확정된 배부를 컨텍스트에 반영(일괄 확정 중 제약 재검증용)."""
        self.done_hist.setdefault(person_id, []).append((type_code, when, amount))
        self.month_count[(person_id, month)] = self.month_count.get((person_id, month), 0) + 1
        if resource_id and resource_id in self.resources:
            self.resources[resource_id].qty_allocated += qty

    def donor_district(self, resource: Resource) -> str:
        d = self.donors.get(resource.donor_id) if resource.donor_id else None
        return d.district if d else ""
