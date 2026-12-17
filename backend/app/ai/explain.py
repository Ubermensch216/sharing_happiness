"""추천 사유 문장. 규칙 기반 문장은 항상 가능하고, LLM 문장은 같은 '사실 목록'만으로 다듬는다."""
from __future__ import annotations

from ..codes import CATEGORY_LABELS, TYPES
from ..db.models import Person, Request, Resource


def facts(person: Person, req: Request, res: Resource, ev: dict, wait_days: int | None = None,
          type_names: dict[str, str] | None = None, cat_labels: dict[str, str] | None = None) -> list[str]:
    """엔진이 계산한 수치만으로 만든 사실 목록(LLM에는 이것만 전달)."""
    t_names = type_names or TYPES
    c_labels = cat_labels or CATEGORY_LABELS
    f = ev["factors"]
    out = [f"보호구분: {person.protection_class}"]
    if wait_days is None and req.requested_at:
        from .. import config
        wait_days = max(0, (config.today() - req.requested_at).days)
    if wait_days is not None:
        out.append(f"요청 후 {wait_days}일 대기")
    if req.ai_tags:
        out.append("특성: " + "·".join(req.ai_tags))
    out.append("최근 12개월 수혜가 적음" if f["fairness"] >= 0.7 else
               ("최근 12개월 수혜가 평균 수준" if f["fairness"] >= 0.4 else "최근 12개월 수혜가 많은 편"))
    if ev["category_match"]:
        out.append(f"요청 세부분류가 자원({c_labels.get(res.category, res.category)})과 일치")
    else:
        out.append(f"요청 유형({t_names.get(res.type, res.type)})이 자원 유형과 일치" if f["need"] >= 0.6
                   else "요청 유형이 자원 유형과 다름")
    if f["proximity"] >= 1.0:
        out.append("기탁자와 같은 동네")
    elif f["proximity"] >= 0.6:
        out.append("기탁자와 인접한 동네")
    out.append(f"종합 적합도 {ev['score']:.0f}점")
    return out


def rule_text(person: Person, req: Request, res: Resource, ev: dict,
              type_names: dict[str, str] | None = None, cat_labels: dict[str, str] | None = None) -> str:
    fs = facts(person, req, res, ev, type_names=type_names, cat_labels=cat_labels)
    return " · ".join(fs[:-1]) + f" — {fs[-1]}"


def rule_text_general(person: Person, ev: dict) -> str:
    """요청 없는 일반 배분 추천 사유(보호구분·장애·공평성·근접성·적합도)."""
    f = ev["factors"]
    parts = [f"보호구분: {person.protection_class}"]
    if (person.disability_type or "").strip():
        parts.append(f"장애: {person.disability_type}")
    parts.append("최근 12개월 수혜가 적음" if f["fairness"] >= 0.7 else
                 ("최근 12개월 수혜가 평균 수준" if f["fairness"] >= 0.4 else "최근 12개월 수혜가 많은 편"))
    if f["proximity"] >= 1.0:
        parts.append("기탁자와 같은 동네")
    elif f["proximity"] >= 0.6:
        parts.append("기탁자와 인접한 동네")
    return " · ".join(parts) + f" — 일반 배분 적합도 {ev['score']:.0f}점"
