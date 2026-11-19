"""LLM 출력 JSON Schema(코드표 enum 강제)와 서버측 검증.
실험상 enum 이 없으면 소형 모델이 자유문장으로 이탈하므로 반드시 enum 으로 묶고, 응답은 다시 검증한다."""
from __future__ import annotations

from typing import Any

from ..codes import ALL_CATEGORIES, CATEGORIES, TYPES, VULNERABILITY_TAGS, type_of_category

_TYPE_ENUM = list(TYPES)


def request_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "needs": {"type": "array", "maxItems": 3, "items": {
                "type": "object",
                "properties": {"type": {"type": "string", "enum": _TYPE_ENUM},
                               "category": {"type": "string", "enum": ALL_CATEGORIES},
                               "item": {"type": "string"}},
                "required": ["type", "category", "item"]}},
            "urgency": {"type": "integer", "minimum": 1, "maximum": 5},
            "vulnerability_tags": {"type": "array", "items": {"type": "string", "enum": VULNERABILITY_TAGS}},
            "summary": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["needs", "urgency", "vulnerability_tags", "summary", "confidence"],
    }


def resource_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": _TYPE_ENUM},
            "category": {"type": "string", "enum": ALL_CATEGORIES},
            "tags": {"type": "array", "maxItems": 5, "items": {"type": "string"}},
            "splittable": {"type": "boolean"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["type", "category", "tags", "splittable", "confidence"],
    }


def resource_photo_schema() -> dict:
    s = resource_schema()
    s["properties"].update({"description": {"type": "string"}, "quantity": {"type": "integer", "minimum": 0},
                            "expires_at": {"type": "string"}})
    s["required"] = ["type", "category", "description", "quantity", "expires_at", "confidence"]
    return s


def validate_request_analysis(obj: Any, type_hint: str | None = None) -> dict:
    """스키마/코드 검증. 잘못된 항목은 버리고, 쓸 수 있는 게 하나도 없으면 ValueError."""
    if not isinstance(obj, dict):
        raise ValueError("객체가 아님")
    needs = []
    for n in obj.get("needs") or []:
        if not isinstance(n, dict):
            continue
        cat, typ = n.get("category"), n.get("type")
        if cat not in ALL_CATEGORIES or typ not in TYPES or type_of_category(cat) != typ:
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


def validate_resource_analysis(obj: Any) -> dict:
    if not isinstance(obj, dict):
        raise ValueError("객체가 아님")
    cat, typ = obj.get("category"), obj.get("type")
    if cat not in ALL_CATEGORIES or typ not in TYPES:
        raise ValueError("분류 코드 오류")
    if type_of_category(cat) != typ:
        typ = type_of_category(cat)
    try:
        conf = min(1.0, max(0.0, float(obj.get("confidence", 0.5))))
    except (TypeError, ValueError):
        conf = 0.5
    return {"type": typ, "category": cat, "tags": [str(t)[:20] for t in (obj.get("tags") or [])][:5],
            "splittable": bool(obj.get("splittable", True)), "confidence": conf}


def categories_text() -> str:
    from ..codes import CATEGORY_LABELS
    lines = []
    for t, name in TYPES.items():
        lines.append(f"- {t} ({name}): " + ", ".join(f"{c}={CATEGORY_LABELS[c]}" for c in CATEGORIES[t]))
    return "\n".join(lines)
