"""LLM 출력 JSON Schema(코드표 enum 강제)와 서버측 검증.
실험상 enum 이 없으면 소형 모델이 자유문장으로 이탈하므로 반드시 enum 으로 묶고, 응답은 다시 검증한다.
동적 카탈로그(taxonomy)가 주어지면 기관이 추가한 커스텀 유형·세부분류도 그대로 반영한다."""
from __future__ import annotations

from typing import Any

from ..codes import ALL_CATEGORIES, CATEGORIES, CATEGORY_LABELS, TYPES, VULNERABILITY_TAGS

Taxonomy = tuple[dict[str, str], dict[str, list[str]], dict[str, str]]


def default_taxonomy() -> Taxonomy:
    return dict(TYPES), {k: list(v) for k, v in CATEGORIES.items()}, dict(CATEGORY_LABELS)


def resolve_taxonomy(taxonomy: Taxonomy | None) -> Taxonomy:
    return taxonomy if taxonomy is not None else default_taxonomy()


def type_of_cat(cat: str | None, categories_map: dict[str, list[str]]) -> str:
    if not cat:
        return ""
    for t, cats in categories_map.items():
        if cat in cats:
            return t
    return cat.split("_", 1)[0] if "_" in cat else ""


def _all_cats(categories_map: dict[str, list[str]]) -> list[str]:
    return [c for cats in categories_map.values() for c in cats]


def request_schema(taxonomy: Taxonomy | None = None) -> dict:
    t_map, c_map, _ = resolve_taxonomy(taxonomy)
    all_cats = _all_cats(c_map) or list(ALL_CATEGORIES)
    return {
        "type": "object",
        "properties": {
            "needs": {"type": "array", "maxItems": 3, "items": {
                "type": "object",
                "properties": {"type": {"type": "string", "enum": list(t_map)},
                               "category": {"type": "string", "enum": all_cats},
                               "item": {"type": "string"}},
                "required": ["type", "category", "item"]}},
            "urgency": {"type": "integer", "minimum": 1, "maximum": 5},
            "vulnerability_tags": {"type": "array", "items": {"type": "string", "enum": VULNERABILITY_TAGS}},
            "summary": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["needs", "urgency", "vulnerability_tags", "summary", "confidence"],
    }


def resource_schema(taxonomy: Taxonomy | None = None) -> dict:
    t_map, c_map, _ = resolve_taxonomy(taxonomy)
    all_cats = _all_cats(c_map) or list(ALL_CATEGORIES)
    return {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": list(t_map)},
            "category": {"type": "string", "enum": all_cats},
            "tags": {"type": "array", "maxItems": 5, "items": {"type": "string"}},
            "splittable": {"type": "boolean"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["type", "category", "tags", "splittable", "confidence"],
    }


def resource_photo_schema(taxonomy: Taxonomy | None = None) -> dict:
    s = resource_schema(taxonomy)
    s["properties"].update({"description": {"type": "string"}, "quantity": {"type": "integer", "minimum": 0},
                            "expires_at": {"type": "string"}})
    s["required"] = ["type", "category", "description", "quantity", "expires_at", "confidence"]
    return s


def validate_request_analysis(obj: Any, taxonomy: Taxonomy | None = None) -> dict:
    """스키마/코드 검증. 잘못된 항목은 버리고, 쓸 수 있는 게 하나도 없으면 ValueError."""
    if not isinstance(obj, dict):
        raise ValueError("객체가 아님")
    t_map, c_map, _ = resolve_taxonomy(taxonomy)
    all_cats = set(_all_cats(c_map))
    needs = []
    for n in obj.get("needs") or []:
        if not isinstance(n, dict):
            continue
        cat, typ = n.get("category"), n.get("type")
        if cat not in all_cats or typ not in t_map or type_of_cat(cat, c_map) != typ:
            continue
        needs.append({"type": typ, "category": cat, "item": str(n.get("item", ""))[:40]})
    if not needs:
        raise ValueError("유효한 needs 없음")
    try:
        urgency = int(obj.get("urgency", 3))
    except (TypeError, ValueError):
        raise ValueError("urgency 형식 오류") from None
    tags = [t for t in (obj.get("vulnerability_tags") or []) if t in VULNERABILITY_TAGS]
    try:
        conf = float(obj.get("confidence", 0.5))
    except (TypeError, ValueError):
        conf = 0.5
    return {"needs": needs[:3], "urgency": min(5, max(1, urgency)), "vulnerability_tags": tags,
            "summary": str(obj.get("summary", ""))[:80], "confidence": min(1.0, max(0.0, conf))}


def validate_resource_analysis(obj: Any, taxonomy: Taxonomy | None = None) -> dict:
    if not isinstance(obj, dict):
        raise ValueError("객체가 아님")
    t_map, c_map, _ = resolve_taxonomy(taxonomy)
    all_cats = set(_all_cats(c_map))
    cat, typ = obj.get("category"), obj.get("type")
    if cat not in all_cats or typ not in t_map:
        raise ValueError("분류 코드 오류")
    owner = type_of_cat(cat, c_map)
    if owner and owner != typ:
        typ = owner
    try:
        conf = min(1.0, max(0.0, float(obj.get("confidence", 0.5))))
    except (TypeError, ValueError):
        conf = 0.5
    return {"type": typ, "category": cat, "tags": [str(t)[:20] for t in (obj.get("tags") or [])][:5],
            "splittable": bool(obj.get("splittable", True)), "confidence": conf}


def categories_text(taxonomy: Taxonomy | None = None) -> str:
    t_map, c_map, c_labels = resolve_taxonomy(taxonomy)
    lines = []
    for t, name in t_map.items():
        lines.append(f"- {t} ({name}): " + ", ".join(f"{c}={c_labels.get(c, c)}" for c in c_map.get(t, [])))
    return "\n".join(lines)
