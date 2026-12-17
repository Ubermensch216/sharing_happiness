"""보조 AI 기능: 추천 사유(설명) 생성, 엑셀 헤더 매핑 제안."""
from __future__ import annotations

import hashlib
import re

from sqlalchemy.orm import Session

from .. import config
from ..db.models import ExplanationCache
from ..matching.context import MatchContext
from ..matching.engine import evaluate_pair
from ..services import catalog
from . import explain, prompts
from .ollama_client import OllamaClient


def facts_sig(facts: list[str]) -> str:
    """사실 목록의 해시 지문. 날짜·이력·요청·자원이 바뀌면 캐시가 자동 무효화된다."""
    return hashlib.sha256("\n".join(facts).encode("utf-8")).hexdigest()[:12]


def cache_key(request_id: int, resource_id: int) -> str:
    return f"{request_id}:{resource_id}:{config.SCORE_VERSION}:{config.PROMPT_VERSION}"


def numbers_ok(text: str, facts: list[str]) -> bool:
    """환각 방지: 생성문에 나온 숫자는 모두 사실 목록에 있던 숫자여야 한다."""
    allowed = set(re.findall(r"\d+", " ".join(facts)))
    return all(n in allowed for n in re.findall(r"\d+", text))


def get_explanation(s: Session, request_id: int, resource_id: int, month: str | None = None) -> dict:
    """즉시 응답: 현재 사실 지문과 일치하는 캐시된 LLM 문장이 있으면 그것, 없으면 규칙 문장."""
    ctx = MatchContext.build(s, month=month)
    if request_id not in ctx.requests or resource_id not in ctx.resources:
        return {"text": "", "source": "none", "pending": False}
    req, res = ctx.requests[request_id], ctx.resources[resource_id]
    ev = evaluate_pair(ctx, request_id, resource_id)
    t_names, c_labels = catalog.type_names(s), catalog.category_labels(s)
    fs = explain.facts(ctx.persons[req.person_id], req, res, ev, type_names=t_names, cat_labels=c_labels)
    sig = facts_sig(fs)
    cached = s.get(ExplanationCache, cache_key(request_id, resource_id))
    if cached and (not cached.facts_hash or cached.facts_hash == sig):
        return {"text": cached.text, "source": cached.source, "pending": False}
    text = " · ".join(fs[:-1]) + f" — {fs[-1]}"
    return {"text": text, "source": "rule", "pending": True, "violations": ev["violations"]}


async def explain_llm(s: Session, request_id: int, resource_id: int, client: OllamaClient | None) -> str | None:
    if client is None or not config.AI_ENABLED:
        return None
    ctx = MatchContext.build(s)
    if request_id not in ctx.requests or resource_id not in ctx.resources:
        return None
    req, res = ctx.requests[request_id], ctx.resources[resource_id]
    ev = evaluate_pair(ctx, request_id, resource_id)
    t_names, c_labels = catalog.type_names(s), catalog.category_labels(s)
    facts = explain.facts(ctx.persons[req.person_id], req, res, ev, type_names=t_names, cat_labels=c_labels)
    key = cache_key(request_id, resource_id)
    sig = facts_sig(facts)
    existing = s.get(ExplanationCache, key)
    if existing and existing.facts_hash == sig:
        return None
    prompt = prompts.load("explain_v1").replace("{facts}", "\n".join(f"- {f}" for f in facts))
    s.commit()                           # LLM 응답(수 초)을 기다리는 동안 DB 읽기 스냅샷/잠금을 잡지 않는다
    try:
        text = await client.chat_text([{"role": "user", "content": prompt}], timeout=60)
    except Exception:  # noqa: BLE001 - 어떤 LLM 실패도 규칙 폴백
        return None
    text = text.strip().strip('"')
    if not text or len(text) > 240 or not numbers_ok(text, facts):
        return None                      # 수치가 어긋나면 폐기 → 규칙 문장 유지
    row = s.get(ExplanationCache, key)
    if row is None:
        s.add(ExplanationCache(key=key, text=text, source="llm", facts_hash=sig))
    else:
        row.text = text
        row.source = "llm"
        row.facts_hash = sig
    s.flush()
    return text


# ---------------- 엑셀 헤더 매핑 제안 ----------------
_SYNONYMS = {
    "name": ["이름", "성명", "대상자", "수혜자", "신청자"], "gender": ["성별", "남녀"],
    "rrn": ["주민등록", "주민번호"], "birth_date": ["생년월일", "생일", "출생"],
    "protection_class": ["보호", "수급", "구분"],
    "district": ["동", "지역", "주소지"], "type": ["유형", "종류"], "detail": ["내용", "상세", "사유"],
    "requested_at": ["요청일", "신청일", "접수일"], "month": ["월"], "solved": ["해결", "처리", "완료"],
    "donor_name": ["기탁자", "후원자"], "donor_phone": ["연락처", "전화"], "donor_addr": ["주소"],
    "description": ["품목", "물품", "자원내용"], "category": ["분류", "세부"], "unit_price": ["단가", "가격"],
    "qty": ["수량", "갯수", "개수"], "expires_at": ["유통", "만료", "기한"], "donated_at": ["기탁일", "후원일"],
}


def fuzzy_headers(unknown: list[str], fields: list[str]) -> dict[str, str]:
    out = {}
    for h in unknown:
        for f in fields:
            if any(k in h for k in _SYNONYMS.get(f, [])):
                out[h] = f
                break
    return out


async def suggest_headers(client: OllamaClient | None, unknown: list[str], fields: list[str]) -> dict:
    """알 수 없는 헤더만 필드 추천(사용자가 미리보기에서 확인). 한 필드에는 열 하나만, 불확실하면 연결하지 않는다."""
    guess = fuzzy_headers(unknown, fields)
    # 규칙이 같은 필드를 두 열에 추천하면 먼저 나온 열만 유지
    seen: set[str] = set()
    for h in list(guess):
        if guess[h] in seen:
            del guess[h]
        else:
            seen.add(guess[h])
    source = "rules"
    rest = [h for h in unknown if h not in guess]
    free = [f for f in fields if f not in seen]                      # LLM 에는 아직 비어 있는 필드만 제시
    if rest and free and client is not None and config.AI_ENABLED:
        schema = {"type": "object", "properties": {"mappings": {"type": "array", "items": {
            "type": "object", "properties": {"header": {"type": "string", "enum": rest},
                                             "field": {"type": "string", "enum": free + ["ignore"]}},
            "required": ["header", "field"]}}}, "required": ["mappings"]}
        try:
            raw = await client.chat_json([
                {"role": "system", "content": "엑셀 열 이름을 가장 알맞은 시스템 필드로 매핑하세요. 열 이름의 뜻이 필드와 분명히 일치할 때만 "
                                              "필드를 고르고, 조금이라도 애매하거나 메모·비고처럼 참고용 열이면 ignore 를 고르세요. "
                                              "한 필드에 두 열을 연결하지 마세요."},
                {"role": "user", "content": f"선택 가능한 필드: {free}\n열 이름: {rest}"}], schema, timeout=60)
            for m in raw.get("mappings", []):
                f = m.get("field")
                if m.get("header") in rest and f in free and f not in seen:
                    guess[m["header"]] = f
                    seen.add(f)
                    source = "llm"
        except Exception:  # noqa: BLE001
            pass
    return {"source": source, "suggestions": guess, "unmapped": [h for h in unknown if h not in guess]}
