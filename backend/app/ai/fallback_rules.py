"""LLM 없이 동작하는 키워드 기반 폴백 분류기. Ollama 장애·타임아웃·스키마 검증 실패 시 사용.
동적 카탈로그(taxonomy)가 주어지면 커스텀 세부분류 라벨도 키워드 후보로 포함한다."""
from __future__ import annotations

import re

from ..codes import CATEGORY_KEYWORDS, TAG_KEYWORDS, URGENT_KEYWORDS
from .schemas import Taxonomy, resolve_taxonomy, type_of_cat


def _keyword_table(taxonomy: Taxonomy | None) -> tuple[dict[str, list[str]], dict[str, str], dict[str, list[str]]]:
    t_map, c_map, c_labels = resolve_taxonomy(taxonomy)
    table: dict[str, list[str]] = {}
    for cats in c_map.values():
        for cat in cats:
            kws = list(CATEGORY_KEYWORDS.get(cat, []))
            if not kws and not cat.endswith("_ETC"):
                # 커스텀 세부분류는 라벨 토큰(2자 이상)을 키워드로 자동 추출
                label = c_labels.get(cat, "")
                tokens = [tok.lower() for tok in re.split(r"[\s/·,()]+", label) if len(tok) >= 2]
                if tokens:
                    kws = tokens
            if kws:
                table[cat] = kws
    return table, t_map, c_map


def _scores(text: str, type_code: str | None = None, taxonomy: Taxonomy | None = None) -> tuple[dict[str, int], dict[str, list[str]]]:
    table, _t_map, c_map = _keyword_table(taxonomy)
    t = (text or "").lower()
    out: dict[str, int] = {}
    for cat, kws in table.items():
        if type_code and type_of_cat(cat, c_map) != type_code:
            continue
        s = sum(len(k) for k in kws if k in t)
        if s:
            out[cat] = s
    return out, table


def infer_category(text: str, type_code: str | None = None, taxonomy: Taxonomy | None = None) -> str | None:
    """텍스트에서 가장 그럴듯한 세부분류. 근거가 없으면 None."""
    sc, _ = _scores(text, type_code, taxonomy)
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


def classify_request(text: str, type_hint: str | None = None, taxonomy: Taxonomy | None = None) -> dict:
    """요청 문장을 LLM 출력과 같은 모양(needs/urgency/tags/summary/confidence)으로 분류."""
    t_map, c_map, _ = resolve_taxonomy(taxonomy)
    sc, table = _scores(text, taxonomy=taxonomy)
    needs: list[dict] = []
    for cat, _ in sorted(sc.items(), key=lambda kv: -kv[1])[:3]:
        needs.append({"type": type_of_cat(cat, c_map), "category": cat, "item": ""})
    if needs:
        t = (text or "").lower()
        for n in needs:
            hits = [k for k in table.get(n["category"], []) if k in t]
            n["item"] = max(hits, key=len) if hits else ""
        confidence = 0.75 if len(needs) == 1 else 0.65
        if type_hint and type_hint not in {n["type"] for n in needs}:
            confidence = 0.5  # 등록 유형과 문장 내용이 다름 → 검토 대상
    elif type_hint in t_map:
        cats = c_map.get(type_hint, [])
        etc = f"{type_hint}_ETC"
        default_cat = etc if etc in cats else (cats[0] if cats else etc)
        needs = [{"type": type_hint, "category": default_cat, "item": (text or "")[:20]}]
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
