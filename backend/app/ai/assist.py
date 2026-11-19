"""보조 AI 기능: 추천 사유(설명) 생성, 자연어 명령 해석(도구 호출), 엑셀 헤더 매핑 제안."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from .. import config
from ..codes import PROTECTION_CLASSES, TYPES, VULNERABILITY_TAGS
from ..db.models import ExplanationCache
from ..matching.context import MatchContext
from ..matching.engine import evaluate_pair
from . import explain, fallback_rules, prompts
from .ollama_client import OllamaClient, OllamaError, OllamaUnavailable


def cache_key(request_id: int, resource_id: int) -> str:
    return f"{request_id}:{resource_id}:{config.SCORE_VERSION}:{config.PROMPT_VERSION}"


def numbers_ok(text: str, facts: list[str]) -> bool:
    """환각 방지: 생성문에 나온 숫자는 모두 사실 목록에 있던 숫자여야 한다."""
    allowed = set(re.findall(r"\d+", " ".join(facts)))
    return all(n in allowed for n in re.findall(r"\d+", text))


def get_explanation(s: Session, request_id: int, resource_id: int, month: str | None = None) -> dict:
    """즉시 응답: 캐시된 LLM 문장이 있으면 그것, 없으면 규칙 문장."""
    cached = s.get(ExplanationCache, cache_key(request_id, resource_id))
    if cached:
        return {"text": cached.text, "source": cached.source, "pending": False}
    ctx = MatchContext.build(s, month=month)
    if request_id not in ctx.requests or resource_id not in ctx.resources:
        return {"text": "", "source": "none", "pending": False}
    ev = evaluate_pair(ctx, request_id, resource_id)
    text = explain.rule_text(ctx.persons[ctx.requests[request_id].person_id], ctx.requests[request_id],
                             ctx.resources[resource_id], ev)
    return {"text": text, "source": "rule", "pending": True, "violations": ev["violations"]}


async def explain_llm(s: Session, request_id: int, resource_id: int, client: OllamaClient | None) -> str | None:
    key = cache_key(request_id, resource_id)
    if s.get(ExplanationCache, key) or client is None or not config.AI_ENABLED:
        return None
    ctx = MatchContext.build(s)
    if request_id not in ctx.requests or resource_id not in ctx.resources:
        return None
    req, res = ctx.requests[request_id], ctx.resources[resource_id]
    ev = evaluate_pair(ctx, request_id, resource_id)
    facts = explain.facts(ctx.persons[req.person_id], req, res, ev)
    prompt = prompts.load("explain_v1").replace("{facts}", "\n".join(f"- {f}" for f in facts))
    s.commit()                           # LLM 응답(수 초)을 기다리는 동안 DB 읽기 스냅샷/잠금을 잡지 않는다
    try:
        text = await client.chat_text([{"role": "user", "content": prompt}], timeout=60)
    except Exception:  # noqa: BLE001 - 어떤 LLM 실패도 규칙 폴백
        return None
    text = text.strip().strip('"')
    if not text or len(text) > 240 or not numbers_ok(text, facts):
        return None                      # 수치가 어긋나면 폐기 → 규칙 문장 유지
    s.add(ExplanationCache(key=key, text=text, source="llm"))
    s.flush()
    return text


# ---------------- 자연어 명령 ----------------
_TYPE_ENUM = list(TYPES)
_WEIGHT_PROPS = {k: {"type": "number", "minimum": 0, "maximum": 1} for k in ("need", "urgency", "vulnerability", "fairness", "proximity")}

TOOLS = [
    {"type": "function", "function": {
        "name": "set_filter", "description": "사람 보드의 필터를 설정한다",
        "parameters": {"type": "object", "properties": {
            "type": {"type": "string", "enum": _TYPE_ENUM}, "protection_class": {"type": "string", "enum": PROTECTION_CLASSES},
            "tag": {"type": "string", "enum": VULNERABILITY_TAGS}, "text": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "set_weights", "description": "점수 가중치를 바꾼다(0~1, 합계는 자동 보정)",
        "parameters": {"type": "object", "properties": _WEIGHT_PROPS}}},
    {"type": "function", "function": {
        "name": "set_strategy", "description": "0=긴급 우선, 1=공평 분배",
        "parameters": {"type": "object", "properties": {"value": {"type": "number", "minimum": 0, "maximum": 1}}, "required": ["value"]}}},
    {"type": "function", "function": {
        "name": "run_autopilot", "description": "AI 자동 배치를 실행한다",
        "parameters": {"type": "object", "properties": {
            "types": {"type": "array", "items": {"type": "string", "enum": _TYPE_ENUM}},
            "strategy": {"type": "number", "minimum": 0, "maximum": 1}}}}},
    {"type": "function", "function": {
        "name": "find_people", "description": "조건에 맞는 사람을 찾는다",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "find_resources", "description": "조건에 맞는 자원을 찾는다",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
]
ALLOWED_TOOLS = {t["function"]["name"] for t in TOOLS}


def validate_action(name: str, args: dict) -> dict | None:
    """화이트리스트 도구만, 인자는 스키마 범위로 정제. 잘못되면 None."""
    if name not in ALLOWED_TOOLS or not isinstance(args, dict):
        return None
    a: dict = {}
    if name == "set_filter":
        if args.get("type") in TYPES:
            a["type"] = args["type"]
        if args.get("protection_class") in PROTECTION_CLASSES:
            a["protection_class"] = args["protection_class"]
        if args.get("tag") in VULNERABILITY_TAGS:
            a["tag"] = args["tag"]
        if isinstance(args.get("text"), str) and args["text"].strip():
            a["text"] = args["text"].strip()[:40]
    elif name == "set_weights":
        for k in _WEIGHT_PROPS:
            try:
                if k in args:
                    a[k] = min(1.0, max(0.0, float(args[k])))
            except (TypeError, ValueError):
                pass
    elif name == "set_strategy":
        try:
            a["value"] = min(1.0, max(0.0, float(args["value"])))
        except (KeyError, TypeError, ValueError):
            return None
    elif name == "run_autopilot":
        if isinstance(args.get("types"), list):
            a["types"] = [t for t in args["types"] if t in TYPES]
        try:
            if "strategy" in args:
                a["strategy"] = min(1.0, max(0.0, float(args["strategy"])))
        except (TypeError, ValueError):
            pass
    else:  # find_*
        q = str(args.get("query", "")).strip()
        if not q:
            return None
        a["query"] = q[:60]
    return {"tool": name, "args": a, "label": action_label(name, a)}


def action_label(name: str, a: dict) -> str:
    if name == "set_filter":
        parts = [TYPES[a["type"]] if "type" in a else None, a.get("protection_class"), a.get("tag"), a.get("text")]
        return "필터: " + ", ".join(p for p in parts if p) if any(parts) else "필터 해제"
    if name == "set_weights":
        return "가중치: " + ", ".join(f"{k} {v:.2f}" for k, v in a.items())
    if name == "set_strategy":
        return f"전략: {'공평 분배' if a['value'] > 0.5 else '긴급 우선' if a['value'] < 0.5 else '균형'} ({a['value']:.2f})"
    if name == "run_autopilot":
        return "AI 자동 배치 실행" + (f" ({', '.join(TYPES[t] for t in a['types'])})" if a.get("types") else "")
    return f"{'사람' if name == 'find_people' else '자원'} 검색: {a['query']}"


def rule_command(text: str) -> list[dict]:
    """LLM 없이 처리 가능한 단순 명령 폴백."""
    t = text.strip()
    actions: list[dict] = []

    def add(name: str, args: dict) -> None:
        v = validate_action(name, args)
        if v:
            actions.append(v)
    flt: dict = {}
    for p in PROTECTION_CLASSES:
        if p in t:
            flt["protection_class"] = p
    for tag in VULNERABILITY_TAGS:
        if tag in t:
            flt["tag"] = tag
    cat = fallback_rules.infer_category(t)
    if cat:
        flt["type"] = cat.split("_")[0]
    if flt:
        add("set_filter", flt)
    if any(k in t for k in ("공평", "골고루", "고르게")):
        add("set_strategy", {"value": 1.0})
    elif any(k in t for k in ("긴급 우선", "급한", "시급")):
        add("set_strategy", {"value": 0.0})
    if any(k in t for k in ("자동 배치", "자동배치", "배치해", "알아서")):
        add("run_autopilot", {"types": [flt["type"]]} if "type" in flt else {})
    return actions


def command_schema() -> dict:
    """명령 해석용 JSON Schema. 도구 이름과 모든 인자를 enum 으로 묶어 소형 모델의 형식 이탈을 막는다
    (gemma4:e2b 는 네이티브 tool calling 에서 인자를 비우거나 조건을 빠뜨리는 일이 있어 구조화 출력이 더 안정적이었다)."""
    props = {
        "tool": {"type": "string", "enum": sorted(ALLOWED_TOOLS)},
        "type": {"type": "string", "enum": ["", *TYPES]},
        "protection_class": {"type": "string", "enum": ["", *PROTECTION_CLASSES]},
        "tag": {"type": "string", "enum": ["", *VULNERABILITY_TAGS]},
        "text": {"type": "string"}, "query": {"type": "string"},
        "value": {"type": "number", "minimum": 0, "maximum": 1},
        "types": {"type": "array", "items": {"type": "string", "enum": _TYPE_ENUM}},
        **{k: {"type": "number", "minimum": 0, "maximum": 1} for k in _WEIGHT_PROPS},
    }
    return {"type": "object", "properties": {
        "actions": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": props, "required": ["tool"]}},
        "message": {"type": "string"}}, "required": ["actions", "message"]}


_ARG_KEYS = {
    "set_filter": ("type", "protection_class", "tag", "text"),
    "set_strategy": ("value",),
    "run_autopilot": ("types", "strategy"),
    "find_people": ("query",), "find_resources": ("query",),
    "set_weights": tuple(_WEIGHT_PROPS),
}


def actions_from_structured(raw: dict) -> list[dict]:
    """구조화 출력 → 검증된 액션. 비어 있는 값은 버리고, 쓸모없는 액션(빈 필터 등)은 제외한다."""
    out: list[dict] = []
    for a in (raw.get("actions") or [])[:6]:
        if not isinstance(a, dict) or a.get("tool") not in _ARG_KEYS:
            continue
        tool = a["tool"]
        args: dict = {}
        for k in _ARG_KEYS[tool]:
            src = "value" if (tool == "run_autopilot" and k == "strategy") else k
            v = a.get(src)
            if v in ("", None, []):
                continue
            args[k] = v
        v = validate_action(tool, args)
        if v is None:
            continue
        if tool == "set_filter" and not v["args"]:      # 인자가 없는 필터 = 사용자 필터를 지워 버리는 동작 → 제안하지 않음
            continue
        if tool == "set_weights" and not v["args"]:
            continue
        if tool == "set_filter":                        # 필터는 화면에 하나만 적용되므로 여러 개면 병합(뒤의 값이 우선)
            prev = next((x for x in out if x["tool"] == "set_filter"), None)
            if prev:
                prev["args"].update(v["args"])
                prev["label"] = action_label("set_filter", prev["args"])
                continue
        out.append(v)
    return out


async def interpret_command(client: OllamaClient | None, text: str) -> dict:
    if client is not None and config.AI_ENABLED:
        try:
            raw = await client.chat_json(
                [{"role": "system", "content": prompts.load("command_v1")}, {"role": "user", "content": f"명령: {text}"}],
                command_schema(), timeout=60)
            actions = actions_from_structured(raw)
            if actions:
                return {"source": "llm", "actions": actions, "message": ""}
            if raw.get("message"):
                return {"source": "llm", "actions": [], "message": str(raw["message"])[:200]}
        except Exception:  # noqa: BLE001 - 어떤 LLM 실패도 규칙 폴백
            pass
    actions = rule_command(text)
    return {"source": "rules", "actions": actions,
            "message": "" if actions else "이해하지 못했습니다. 예: '이번 달 쌀은 기초수급 어르신 먼저', '자동 배치 해줘'"}


# ---------------- 엑셀 헤더 매핑 제안 ----------------
_SYNONYMS = {
    "name": ["이름", "성명", "대상자", "수혜자", "신청자"], "protection_class": ["보호", "수급", "구분"],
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
