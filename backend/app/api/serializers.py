from __future__ import annotations

import re
from datetime import date

from .. import config
from ..codes import CATEGORY_LABELS, TYPE_ICONS, TYPES
from ..db.models import Allocation, Donor, Person, Request, Resource
from ..matching import eligibility as el
from ..matching.context import MatchContext


_CAT_CODE_RE = re.compile(r"\b([A-Z]{2}_[A-Z]+)\b")


def humanize_review_reason(reason: str, cat_labels: dict[str, str] | None = None) -> str:
    """기존에 코드(예: MD_BILL)로 저장된 검토 사유도 화면에는 한글 분류명으로 보여 준다."""
    if not reason:
        return ""
    labels = cat_labels or CATEGORY_LABELS
    return _CAT_CODE_RE.sub(lambda m: labels.get(m.group(1), m.group(1)), reason)


def mask_name(name: str) -> str:
    if len(name) <= 1:
        return name
    return name[0] + "○" * (len(name) - 1)


def mask_phone(p: str) -> str:
    digits = [c for c in p if c.isdigit()]
    if len(digits) < 8:
        return "●●●"
    return f"{''.join(digits[:3])}-****-{''.join(digits[-4:])}"


def d(v: date | None) -> str | None:
    return v.isoformat() if v else None


def person_out(p: Person, mask: bool) -> dict:
    return {"id": p.id, "name": mask_name(p.name) if mask else p.name, "protection_class": p.protection_class,
            "district": p.district, "birth_year": p.birth_year, "birth_date": d(p.birth_date),
            "household_note": "" if mask else p.household_note,
            "phone": mask_phone(p.phone) if (mask and p.phone) else p.phone, "history_only": p.history_only}


def request_out(r: Request, p: Person, mask: bool, today: date | None = None, draft_ids: list[int] | None = None) -> dict:
    today = today or config.today()
    wait = max(0, (today - r.requested_at).days) if r.requested_at else 0
    return {
        "id": r.id, "person_id": p.id, "name": mask_name(p.name) if mask else p.name,
        "protection_class": p.protection_class, "district": p.district, "type": r.type, "type_icon": TYPE_ICONS.get(r.type, ""),
        "category": r.category, "detail": r.detail, "requested_at": d(r.requested_at), "month": r.month,
        "wait_days": wait, "status": r.status, "ai_status": r.ai_status, "ai_needs": r.ai_needs or [],
        "ai_urgency": r.ai_urgency, "ai_tags": r.ai_tags or [], "ai_summary": r.ai_summary,
        "ai_confidence": r.ai_confidence, "review_reason": humanize_review_reason(r.review_reason), "reviewed": r.reviewed,
        "draft_ids": draft_ids or [],
    }


def donor_out(dn: Donor | None, mask: bool) -> dict | None:
    if dn is None:
        return None
    return {"id": dn.id, "name": mask_name(dn.name) if mask else dn.name, "district": dn.district,
            "phone": mask_phone(dn.phone) if (mask and dn.phone) else dn.phone,
            "addr": (dn.district or "") if mask else dn.addr}


def resource_out(r: Resource, mask: bool, ctx: MatchContext | None = None, cat_labels: dict[str, str] | None = None) -> dict:
    labels = cat_labels or CATEGORY_LABELS
    drafted = ctx.draft_qty_by_resource.get(r.id, 0) if ctx else 0
    days = el.expiry_days(ctx, r) if ctx else ((r.expires_at - config.today()).days if r.expires_at else None)
    return {
        "id": r.id, "type": r.type, "type_icon": TYPE_ICONS.get(r.type, ""), "category": r.category,
        "category_label": labels.get(r.category, r.category), "description": r.description,
        "color": r.color or "", "donor": donor_out(r.donor, mask), "unit_price": r.unit_price, "qty_total": r.qty_total,
        "qty_allocated": r.qty_allocated, "qty_drafted": drafted, "qty_remaining": r.qty_remaining,
        "qty_free": max(0, r.qty_remaining - drafted), "expires_at": d(r.expires_at), "expiry_days": days,
        "expiring_soon": bool(ctx and el.is_expiring_soon(ctx, r)), "expired": days is not None and days < 0,
        "donated_at": d(r.donated_at), "month": r.month, "version": r.version, "ai_status": r.ai_status,
        "ai_category": r.ai_category, "ai_category_label": labels.get(r.ai_category, r.ai_category),
        "ai_tags": r.ai_tags or [], "review_reason": humanize_review_reason(r.review_reason, labels), "reviewed": r.reviewed,
    }


def allocation_out(a: Allocation, mask: bool, person: Person | None = None) -> dict:
    p = person or a.person
    return {
        "id": a.id, "resource_id": a.resource_id, "request_id": a.request_id, "person_id": a.person_id,
        "person_name": (mask_name(p.name) if mask else p.name) if p else "", "district": p.district if p else "",
        "protection_class": p.protection_class if p else "", "type": a.type, "type_icon": TYPE_ICONS.get(a.type, ""),
        "category": a.category, "description": a.description, "donor_name": mask_name(a.donor_name) if mask else a.donor_name,
        "qty": a.qty, "unit_price": a.unit_price, "amount": a.amount, "status": a.status, "source": a.source,
        "score": a.score, "chips": (a.score_breakdown or {}).get("chips", []), "reason_text": a.reason_text,
        "rule_override_note": a.rule_override_note, "violations": a.violations or [], "batch_id": a.batch_id,
        "month": a.month, "allocate_date": d(a.allocate_date),
    }


def type_name(t: str) -> str:
    return TYPES.get(t, t)
