"""LLM 없이 동작하는 키워드 기반 폴백 분류기. Ollama 장애·타임아웃·스키마 검증 실패 시 사용."""
from __future__ import annotations

from ..codes import (CATEGORY_KEYWORDS, TAG_KEYWORDS, TYPES, URGENT_KEYWORDS, type_of_category)


def _scores(text: str, type_code: str | None = None) -> dict[str, int]:
    t = (text or "").lower()
    out: dict[str, int] = {}
    for cat, kws in CATEGORY_KEYWORDS.items():
        if type_code and type_of_category(cat) != type_code:
            continue
        s = sum(len(k) for k in kws if k in t)
        if s:
            out[cat] = s
    return out


def infer_category(text: str, type_code: str | None = None) -> str | None:
    """텍스트에서 가장 그럴듯한 세부분류. 근거가 없으면 None."""
    sc = _scores(text, type_code)
    if not sc:
        return None
    return max(sc.items(), key=lambda kv: kv[1])[0]


def infer_tags(text: str) -> list[str]:
    t = (text or "").lower()
    return [tag for tag, kws in TAG_KEYWORDS.items() if any(k in t for k in kws)]


def infer_urgency(text: str) -> int:
    t = text or ""
    hits = sum(1 for k in URGENT_KEYWORDS if k in t)
    return min(5, 3 + hits) if hits else 3


def classify_request(text: str, type_hint: str | None = None) -> dict:
    """요청 문장을 LLM 출력과 같은 모양(needs/urgency/tags/summary/confidence)으로 분류."""
    sc = _scores(text)
    needs: list[dict] = []
    for cat, _ in sorted(sc.items(), key=lambda kv: -kv[1])[:3]:
        needs.append({"type": type_of_category(cat), "category": cat, "item": ""})
    if needs:
        t = (text or "").lower()
        for n in needs:
            hits = [k for k in CATEGORY_KEYWORDS[n["category"]] if k in t]
            n["item"] = max(hits, key=len) if hits else ""
        confidence = 0.75 if len(needs) == 1 else 0.65
        if type_hint and type_hint not in {n["type"] for n in needs}:
            confidence = 0.5  # 등록 유형과 문장 내용이 다름 → 검토 대상
    elif type_hint in TYPES:
        needs = [{"type": type_hint, "category": f"{type_hint}_ETC", "item": (text or "")[:20]}]
        confidence = 0.65  # 문장에 단서가 없으면 등록된 유형을 신뢰
    else:
        needs, confidence = [], 0.2
    tags = infer_tags(text)
    return {
        "needs": needs,
        "urgency": infer_urgency(text),
        "vulnerability_tags": tags,
        "summary": (text or "").strip()[:60],
        "confidence": confidence,
    }
