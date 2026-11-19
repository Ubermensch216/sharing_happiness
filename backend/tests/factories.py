from __future__ import annotations

from datetime import date, datetime

from app.db.models import Allocation, Donor, Person, Request, Resource


def person(s, name="홍길동", district="가동", prot="일반", **kw):
    p = Person(name=name, district=district, protection_class=prot, **kw)
    s.add(p)
    s.flush()
    return p


def request(s, p, type_="MF", requested=date(2026, 11, 1), status="open", detail="", **kw):
    r = Request(person_id=p.id, type=type_, requested_at=requested, month=requested.strftime("%Y-%m"),
                status=status, detail=detail, **kw)
    s.add(r)
    s.flush()
    return r


def donor(s, name="기탁자", district="가동"):
    d = Donor(name=name, district=district)
    s.add(d)
    s.flush()
    return d


def resource(s, type_="MF", category="MF_RICE", qty=5, price=1000, donor_=None, expires=None, desc="쌀", **kw):
    r = Resource(type=type_, category=category, description=desc, qty_total=qty, unit_price=price,
                 donor_id=donor_.id if donor_ else None, expires_at=expires, **kw)
    s.add(r)
    s.flush()
    return r


def done_alloc(s, p, type_="MF", when=date(2026, 8, 19), amount=1000, status="delivered", resource_=None, request_=None):
    a = Allocation(person_id=p.id, type=type_, category=f"{type_}_ETC", description="x", qty=1, unit_price=amount,
                   amount=amount, status=status, source="import", allocate_date=when, month=when.strftime("%Y-%m"),
                   confirmed_at=datetime.combine(when, datetime.min.time()),
                   resource_id=resource_.id if resource_ else None, request_id=request_.id if request_ else None)
    s.add(a)
    s.flush()
    return a
