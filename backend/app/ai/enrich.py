"""등록 시점 enrichment (하이브리드 2·3단계): bge-m3 임베딩 + gemma 구조화 분석, 실패 시 규칙 폴백.
원본 필드는 덮어쓰지 않고 ai_* 컬럼에만 기록한다(모델명·프롬프트 버전 포함)."""
from __future__ import annotations

import json
import re
import time
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from .. import config
from ..codes import ALL_CATEGORIES, CATEGORIES, CATEGORY_LABELS, TYPES, type_of_category
from ..db.models import AiJob, Request, Resource
from . import fallback_rules, prompts, schemas
from .ollama_client import OllamaClient, OllamaError, OllamaUnavailable
from .vectors import normalize, to_blob

CONF_REVIEW = 0.6   # 이 미만이면 AI 검토함


def request_text(req: Request) -> str:
    """임베딩/프롬프트용 텍스트. 이름·연락처·주소는 넣지 않는다."""
    return f"{TYPES.get(req.type, req.type)}: {req.detail}".strip()


def resource_text(res: Resource) -> str:
    return f"{TYPES.get(res.type, res.type)} {res.description}".strip()


def _record_job(s: Session, kind: str, entity: str, entity_id: int, inp: str, t0: float,
                output: Any = None, error: str = "") -> None:
    """AI 작업 기록. LLM 응답을 받은 뒤 결과 저장과 함께 한 번에 쓴다(응답을 기다리는 동안 DB 쓰기 잠금을 잡지 않기 위해)."""
    out = "" if output is None else (output if isinstance(output, str) else json.dumps(output, ensure_ascii=False))
    s.add(AiJob(kind=kind, entity=entity, entity_id=entity_id, status="failed" if error else "done",
                prompt_ver=config.PROMPT_VERSION, input=inp, output=out, error=error,
                duration_ms=int((time.perf_counter() - t0) * 1000)))


# ---------------- 라벨 임베딩 캐시(분류 불일치 탐지용) ----------------
_label_vecs: dict[str, np.ndarray] = {}


async def label_vectors(client: OllamaClient) -> dict[str, np.ndarray]:
    if len(_label_vecs) == len(ALL_CATEGORIES):
        return _label_vecs
    texts = [f"{TYPES[type_of_category(c)]} {CATEGORY_LABELS[c]}" for c in ALL_CATEGORIES]
    vecs = await client.embed(texts)
    for c, v in zip(ALL_CATEGORIES, vecs):
        _label_vecs[c] = normalize(v)
    return _label_vecs


def nearest_category(vec: np.ndarray, labels: dict[str, np.ndarray], type_code: str | None = None) -> tuple[str, float, float]:
    """(최근접 분류, 코사인, 2위와의 격차). *_ETC 는 '일반 라벨'이라 제외."""
    sims = sorted(((float(np.dot(vec, lv)), c) for c, lv in labels.items()
                   if not c.endswith("_ETC") and (type_code is None or type_of_category(c) == type_code)), reverse=True)
    if not sims:
        return "", 0.0, 0.0
    gap = sims[0][0] - (sims[1][0] if len(sims) > 1 else 0.0)
    return sims[0][1], sims[0][0], gap


# ---------------- 요청 ----------------
async def analyze_request_text(client: OllamaClient | None, text: str, type_hint: str | None) -> tuple[dict, str]:
    """(분석결과, 출처 'llm'|'fallback'). LLM 실패 시 규칙 폴백."""
    if client is not None and config.AI_ENABLED:
        try:
            system = prompts.load("request_v1").replace("{categories}", schemas.categories_text())
            user = f"입력: 등록유형={TYPES.get(type_hint or '', '미지정')} / {text}"
            raw = await client.chat_json([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                         schemas.request_schema())
            return schemas.validate_request_analysis(raw, type_hint), "llm"
        except Exception:  # noqa: BLE001 - LLM 계층의 어떤 실패도 규칙 폴백으로
            pass
    return fallback_rules.classify_request(text, type_hint), "fallback"


async def enrich_request(s: Session, request_id: int, client: OllamaClient | None) -> dict:
    """요청 1건 분석. 중요: LLM/임베딩을 기다리는 동안에는 DB 트랜잭션을 열어 두지 않는다
    (SQLite 는 쓰기 잠금이 하나뿐이라, 수 초 걸리는 LLM 호출 중 잠금을 잡으면 사용자의 드롭·확정이 'database is locked' 로 실패한다)."""
    req = s.get(Request, request_id)
    if req is None:
        return {"status": "missing"}
    text, detail, rtype = request_text(req), req.detail, req.type
    s.commit()                                   # 읽기 스냅샷 해제 — 이후 await 동안 DB 를 붙잡지 않음
    t0 = time.perf_counter()
    status = "fallback"
    try:
        res, source = await analyze_request_text(client, detail or text, rtype)
        vec = None
        if client is not None and config.AI_ENABLED:
            try:   # 분석된 품목을 문장에 보강해 임베딩
                extra = " ".join(n["item"] for n in res["needs"] if n.get("item"))
                vec = (await client.embed([f"{text} {extra}".strip()]))[0]
            except Exception:  # noqa: BLE001
                vec = None
        # ---- 여기부터 DB 쓰기(짧게). 호출자가 곧바로 commit 한다 ----
        req.ai_needs = res["needs"]
        req.ai_urgency = res["urgency"]
        req.ai_tags = res.get("vulnerability_tags", [])
        req.ai_summary = res.get("summary", "")
        req.ai_confidence = res["confidence"]
        req.ai_model = config.LLM_MODEL if source == "llm" else "rules"
        req.ai_version = config.PROMPT_VERSION
        status = "done" if source == "llm" else "fallback"
        req.ai_status = status
        if vec is not None:
            req.embedding = to_blob(vec)
        reasons = []
        if req.ai_confidence is not None and req.ai_confidence < CONF_REVIEW:
            reasons.append(f"AI 분석 신뢰도가 낮음({round(req.ai_confidence * 100)}%) — 직접 확인이 필요합니다")
        types = {n["type"] for n in req.ai_needs}
        if types and req.type not in types:
            reasons.append(f"등록 유형({TYPES.get(req.type, req.type)})과 AI 판정({', '.join(TYPES[t] for t in sorted(types))})이 다름")
        req.review_reason = " / ".join(reasons)
        req.reviewed = False if reasons else req.reviewed
        _record_job(s, "request_analysis", "request", req.id, text, t0, {"source": source, "result": res})
    except Exception as e:  # noqa: BLE001
        req.ai_status = "failed"
        _record_job(s, "request_analysis", "request", req.id, text, t0, error=repr(e))
        status = "failed"
    s.flush()
    return {"status": status, "request_id": req.id}


# ---------------- 자원 ----------------
async def enrich_resource(s: Session, resource_id: int, client: OllamaClient | None) -> dict:
    res = s.get(Resource, resource_id)
    if res is None:
        return {"status": "missing"}
    text, desc, category = resource_text(res), res.description, res.category
    s.commit()                                   # await 동안 DB 를 붙잡지 않음(enrich_request 주석 참고)
    t0 = time.perf_counter()
    status = "fallback"
    try:
        suggested = fallback_rules.infer_category(desc) or ""
        confidence = 0.6 if suggested else 0.4
        source = "rules"
        vec = None
        tags: list[str] | None = None
        splittable: bool | None = None
        if client is not None and config.AI_ENABLED:
            try:
                vec = (await client.embed([text]))[0]
                labels = await label_vectors(client)
                near, cos, gap = nearest_category(normalize(vec), labels)
                if not suggested and near and cos >= 0.55 and gap >= 0.04:
                    suggested, confidence, source = near, min(0.8, cos), "embedding"
            except Exception:  # noqa: BLE001
                pass
            try:
                system = prompts.load("resource_v1").replace("{categories}", schemas.categories_text())
                raw = await client.chat_json([{"role": "system", "content": system},
                                              {"role": "user", "content": f"입력: {desc}"}], schemas.resource_schema())
                v = schemas.validate_resource_analysis(raw)
                suggested, confidence, source = v["category"], v["confidence"], "llm"
                tags, splittable = v["tags"], v["splittable"]
            except Exception:  # noqa: BLE001 - LLM 계층의 어떤 실패도 규칙 폴백으로
                pass
        # ---- 여기부터 DB 쓰기(짧게) ----
        if vec is not None:
            res.embedding = to_blob(vec)
        if tags is not None:
            res.ai_tags, res.ai_splittable = tags, bool(splittable)
        res.ai_category = suggested
        res.ai_confidence = confidence
        res.ai_model = config.LLM_MODEL if source == "llm" else ("bge-m3" if source == "embedding" else "rules")
        res.ai_version = config.PROMPT_VERSION
        status = "done" if source == "llm" else "fallback"
        res.ai_status = status
        reasons: list[str] = []
        # '기타(_ETC)' 는 포괄 분류라 제안으로서 정보가 없으므로, 구체 분류끼리 어긋날 때만 검토 대상으로 올린다
        if suggested and suggested != category and not category.endswith("_ETC") and not suggested.endswith("_ETC"):
            cur_label = CATEGORY_LABELS.get(category, category)
            sug_label = CATEGORY_LABELS.get(suggested, suggested)
            reasons.append(f"현재 분류('{cur_label}')와 내용('{desc}')이 어긋남 → AI 제안: '{sug_label}'")
        res.review_reason = " / ".join(reasons)
        res.reviewed = False if reasons else res.reviewed
        _record_job(s, "resource_analysis", "resource", res.id, text, t0,
                    {"source": source, "suggested": suggested, "confidence": confidence})
    except Exception as e:  # noqa: BLE001
        res.ai_status = "failed"
        _record_job(s, "resource_analysis", "resource", res.id, text, t0, error=repr(e))
        status = "failed"
    s.flush()
    return {"status": status, "resource_id": res.id}


# ---------------- 빠른 등록(문장 → 미리보기) ----------------
async def parse_request_preview(client: OllamaClient | None, text: str, type_hint: str | None = None) -> dict:
    res, source = await analyze_request_text(client, text, type_hint)
    first = res["needs"][0] if res["needs"] else {"type": type_hint or "", "category": "", "item": ""}
    return {"source": source, "type": first["type"], "category": first["category"], "needs": res["needs"],
            "urgency": res["urgency"], "tags": res.get("vulnerability_tags", []), "summary": res.get("summary", ""),
            "confidence": res["confidence"]}


async def parse_resource_preview(client: OllamaClient | None, text: str) -> dict:
    cat = fallback_rules.infer_category(text)
    out = {"source": "rules", "type": type_of_category(cat) if cat else "", "category": cat or "", "description": text.strip(),
           "confidence": 0.6 if cat else 0.3, "tags": [], "splittable": True}
    # 수량은 개수 단위만 인식한다(10kg 같은 규격은 수량이 아님)
    qty = re.search(r"(\d+)\s*(개|박스|상자|포대|포|세트|명|건|장|병|봉지|팩|권)", text)
    out["quantity"] = int(qty.group(1)) if qty else None
    if client is not None and config.AI_ENABLED:
        try:
            system = prompts.load("resource_v1").replace("{categories}", schemas.categories_text())
            raw = await client.chat_json([{"role": "system", "content": system}, {"role": "user", "content": f"입력: {text}"}],
                                         schemas.resource_schema())
            out.update(schemas.validate_resource_analysis(raw))
            out["source"] = "llm"
        except Exception:  # noqa: BLE001 - LLM 계층의 어떤 실패도 규칙 폴백으로
            pass
    return out


async def parse_resource_photo(client: OllamaClient, image: bytes) -> dict:
    """기탁 물품 사진/기탁서 → 자원 등록 폼 자동 채움(미리보기). 사용자가 확인 후 저장한다."""
    system = prompts.load("resource_v1").replace("{categories}", schemas.categories_text())
    user = ("사진 속 기탁 물품/기탁서에 적힌 내용만 읽어 채우세요. 추측하지 마세요.\n"
            "- description: 품목명과 규격(예: '백미 10kg').\n"
            "- quantity: 포대·박스·개·세트·명·건 같은 '개수' 단위로 적힌 수량만. kg·L 같은 무게·용량은 수량이 아니라 description 에 넣습니다.\n"
            "- expires_at: 유통기한을 YYYY-MM-DD 로. 적혀 있지 않으면 빈 문자열.\n"
            "- type/category: description 에 맞는 코드.")
    raw = await client.chat_json([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                 schemas.resource_photo_schema(), images=[image], timeout=120)
    v = schemas.validate_resource_analysis({**raw, "tags": raw.get("tags", []), "splittable": raw.get("splittable", True)})
    exp = str(raw.get("expires_at", "") or "")
    return {**v, "description": str(raw.get("description", ""))[:100], "quantity": int(raw.get("quantity", 0) or 0),
            "expires_at": exp if re.match(r"^\d{4}-\d{2}-\d{2}$", exp) else "", "source": "vision"}
