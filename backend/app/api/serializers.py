from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

from .. import config
from ..codes import CATEGORY_LABELS, TYPE_ICONS
from ..db.models import Allocation, Donor, Person, Request, Resource
from ..matching import eligibility as el
from ..matching.context import MatchContext
from ..services.roster import is_member

_CAT_CODE_RE = re.compile(r"\b([A-Z0-9]{2,8}_[A-Z0-9]+)\b")


def humanize_review_reason(reason: str, cat_labels: dict[str, str] | None = None) -> str:
    """기존에 코드(예: MD_BILL)로 저장된 검토 사유도 화면에는 한글 분류명으로 보여 준다."""
    if not reason:
        return ""
    labels = cat_labels or CATEGORY_LABELS
    return _CAT_CODE_RE.sub(lambda m: labels.get(m.group(1), m.group(1)), reason)


def d(v: date | None) -> str | None:
    return v.isoformat() if v else None


def member_out(m: Person, show_rrn: Callable[[str], str]) -> dict:
    """가구주 행 아래·상세 창에서 보여 주는 가구원 요약."""
    return {
        "id": m.id, "name": m.name, "relation_to_head": m.relation_to_head or "", "gender": m.gender or "",
        "birth_date": d(m.birth_date), "rrn_display": show_rrn(m.rrn), "qualification": m.qualification or "",
        "qualifications": list(m.qualifications or []), "qualification_class": m.qualification_class or "",
        "protection_class": m.protection_class, "medical_aid": m.medical_aid or "",
        "disability_type": m.disability_type or "", "disability_grade": m.disability_grade or "",
        "mobile": m.mobile or "", "phone": m.phone or "", "roster_status": m.roster_status or "",
    }


def person_out(p: Person, show_rrn: Callable[[str], str]) -> dict:
    """show_rrn: 설정(mask_rrn)에 따라 원문 또는 뒷자리를 가린 값을 만드는 함수(settings.rrn_formatter)."""
    return {
        "id": p.id, "name": p.name, "gender": p.gender or "",
        "protection_class": p.protection_class, "district": p.district,
        "birth_year": p.birth_year, "birth_date": d(p.birth_date),
        "household_note": p.household_note, "phone": p.phone, "history_only": p.history_only,
        "rrn_display": show_rrn(p.rrn), "has_rrn": bool(p.rrn),
        "qualification": p.qualification or "", "qualifications": list(p.qualifications or []),
        "qualification_class": p.qualification_class or "",
        "household_size": p.household_size, "head_name": p.head_name or "", "head_rrn_display": show_rrn(p.head_rrn),
        "relation_to_head": p.relation_to_head or "", "address": p.address or "", "medical_aid": p.medical_aid or "",
        "disability_type": p.disability_type or "", "disability_grade": p.disability_grade or "",
        "mobile": p.mobile or "", "held_qualifications": p.held_qualifications or "",
        "roster_status": p.roster_status or "", "dropped_at": p.dropped_at.isoformat(timespec="minutes") if p.dropped_at else None,
        "dropped_reason": p.dropped_reason or "",
        "is_member": is_member(p),          # 가구원이면 대상자가 아니다(가구주 아래 종속)
    }


def request_out(r: Request, p: Person, today: date | None = None, draft_ids: list[int] | None = None,
                cat_labels: dict[str, str] | None = None, type_icons: dict[str, str] | None = None) -> dict:
    today = today or config.today()
    wait = max(0, (today - r.requested_at).days) if r.requested_at else 0
    icons = type_icons or TYPE_ICONS
    return {
        "id": r.id, "person_id": p.id, "name": p.name, "gender": p.gender or "",
        "protection_class": p.protection_class, "district": p.district, "type": r.type, "type_icon": icons.get(r.type, ""),
        "qualifications": list(p.qualifications or []), "qualification_class": p.qualification_class or "",
        "category": r.category, "detail": r.detail, "requested_at": d(r.requested_at), "month": r.month,
        "wait_days": wait, "status": r.status, "ai_status": r.ai_status, "ai_needs": r.ai_needs or [],
        "ai_urgency": r.ai_urgency, "ai_tags": r.ai_tags or [], "ai_summary": r.ai_summary,
        "ai_confidence": r.ai_confidence, "review_reason": humanize_review_reason(r.review_reason, cat_labels), "reviewed": r.reviewed,
        "draft_ids": draft_ids or [], "member_id": r.member_id,
    }


def donor_out(dn: Donor | None) -> dict | None:
    if dn is None:
        return None
    return {"id": dn.id, "name": dn.name, "district": dn.district, "phone": dn.phone, "addr": dn.addr}


def resource_out(r: Resource, ctx: MatchContext | None = None, cat_labels: dict[str, str] | None = None,
                 type_icons: dict[str, str] | None = None) -> dict:
    labels = cat_labels or CATEGORY_LABELS
    icons = type_icons or TYPE_ICONS
    drafted = ctx.draft_qty_by_resource.get(r.id, 0) if ctx else 0
    days = el.expiry_days(ctx, r) if ctx else ((r.expires_at - config.today()).days if r.expires_at else None)
    return {
        "id": r.id, "type": r.type, "type_icon": icons.get(r.type, ""), "category": r.category,
        "category_label": labels.get(r.category, r.category), "description": r.description,
        "color": r.color or "", "donor": donor_out(r.donor), "unit_price": r.unit_price, "qty_total": r.qty_total,
        "qty_allocated": r.qty_allocated, "qty_drafted": drafted, "qty_remaining": r.qty_remaining,
        "qty_free": max(0, r.qty_remaining - drafted), "expires_at": d(r.expires_at), "expiry_days": days,
        "expiring_soon": bool(ctx and el.is_expiring_soon(ctx, r)), "expired": days is not None and days < 0,
        "donated_at": d(r.donated_at), "month": r.month, "version": r.version, "ai_status": r.ai_status,
        "ai_category": r.ai_category, "ai_category_label": labels.get(r.ai_category, r.ai_category),
        "ai_tags": r.ai_tags or [], "review_reason": humanize_review_reason(r.review_reason, labels), "reviewed": r.reviewed,
    }


def alloc_date(a: Allocation) -> str | None:
    """배부 일자: 배부일 → 확정 시각 → 배분 월 순으로 있는 값을 쓴다(엑셀 이관분은 월만 있을 수 있음)."""
    if a.allocate_date:
        return a.allocate_date.isoformat()
    if a.confirmed_at:
        return a.confirmed_at.date().isoformat()
    return a.month or None


def allocation_out(a: Allocation, person: Person | None = None, type_icons: dict[str, str] | None = None) -> dict:
    p = person or a.person
    icons = type_icons or TYPE_ICONS
    return {
        "id": a.id, "resource_id": a.resource_id, "request_id": a.request_id, "person_id": a.person_id,
        "person_name": p.name if p else "", "gender": (p.gender or "") if p else "",
        "district": p.district if p else "", "protection_class": p.protection_class if p else "",
        "type": a.type, "type_icon": icons.get(a.type, ""), "category": a.category,
        "description": a.description, "donor_name": a.donor_name,
        "qty": a.qty, "unit_price": a.unit_price, "amount": a.amount, "status": a.status, "source": a.source,
        "score": a.score, "chips": (a.score_breakdown or {}).get("chips", []), "reason_text": a.reason_text,
        "rule_override_note": a.rule_override_note, "violations": a.violations or [], "batch_id": a.batch_id,
        "month": a.month, "allocate_date": d(a.allocate_date), "date": alloc_date(a), "member_id": a.member_id,
    }
