"""AI 기능 엔드포인트. 모두 '제안'만 반환하며 DB 는 사용자가 확정할 때만 바뀐다."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Request as HttpRequest, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..ai import assist, enrich
from ..ai.ollama_client import OllamaError, OllamaUnavailable, active_client, get_client
from ..db.models import Request, Resource
from ..io.excel_import import MAPS
from .deps import get_db

router = APIRouter(prefix="/api/ai", tags=["ai"])

MAX_PHOTO_BYTES = 10 * 1024 * 1024


@router.get("/status")
async def status(request: HttpRequest):
    health = await get_client().health() if config.AI_ENABLED else {"ok": False, "disabled": True}
    q = getattr(request.app.state, "ai_queue", None)
    return {"enabled": config.AI_ENABLED, "ollama": health,
            "available": bool(config.AI_ENABLED and health.get("ok") and health.get("llm_ready")),
            "embed_available": bool(config.AI_ENABLED and health.get("ok") and health.get("embed_ready")),
            "queue": q.stats() if q else None}


class TextIn(BaseModel):
    text: str
    type_hint: str | None = None


@router.post("/parse/request")
async def parse_request(body: TextIn):
    if not body.text.strip():
        raise HTTPException(422, "문장을 입력하세요")
    return await enrich.parse_request_preview(active_client(), body.text, body.type_hint)


@router.post("/parse/resource")
async def parse_resource(body: TextIn):
    if not body.text.strip():
        raise HTTPException(422, "문장을 입력하세요")
    return await enrich.parse_resource_preview(active_client(), body.text)


@router.post("/parse/resource-photo")
async def parse_photo(file: UploadFile = File(...)):
    if not config.AI_ENABLED:
        raise HTTPException(503, "AI 가 꺼져 있습니다")
    data = await file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "이미지가 너무 큽니다 (최대 10MB)")
    try:
        return await enrich.parse_resource_photo(get_client(), data)
    except (OllamaUnavailable, OllamaError, ValueError) as e:
        raise HTTPException(503, f"사진 분석에 실패했습니다: {e}") from e


class CommandIn(BaseModel):
    text: str


@router.post("/command")
async def command(body: CommandIn):
    return await assist.interpret_command(active_client(), body.text)


class HeaderIn(BaseModel):
    kind: str
    headers: list[str]


@router.post("/map-headers")
async def map_headers(body: HeaderIn):
    if body.kind not in MAPS:
        raise HTTPException(422, "kind 는 beneficiaries|resources|allocations")
    fields = sorted(set(MAPS[body.kind].values()))
    unknown = [h for h in body.headers if h not in MAPS[body.kind]]
    return await assist.suggest_headers(active_client(), unknown, fields)


@router.get("/explain")
def explain(request: HttpRequest, request_id: int, resource_id: int, month: str | None = None, db: Session = Depends(get_db)):
    """즉시: 캐시된 LLM 문장 또는 규칙 문장. 캐시가 없으면 LLM 작업을 큐에 올리고 SSE(explanation)로 알림."""
    out = assist.get_explanation(db, request_id, resource_id, month)
    q = getattr(request.app.state, "ai_queue", None)
    if out.get("pending") and q is not None:
        q.enqueue("explain", {"request_id": request_id, "resource_id": resource_id}, priority=0)
    elif out.get("pending"):
        out["pending"] = False
    return out


@router.post("/reanalyze")
def reanalyze(request: HttpRequest, db: Session = Depends(get_db)):
    """모든 요청/자원의 AI 분석을 다시 수행(일괄, 낮은 우선순위)."""
    q = getattr(request.app.state, "ai_queue", None)
    if q is None:
        raise HTTPException(503, "AI 큐가 실행 중이 아닙니다")
    n = 0
    for rid in db.scalars(select(Request.id).where(Request.status.in_(("open", "matched")))):
        n += q.enqueue("request", {"id": rid}, priority=2)
    for rid in db.scalars(select(Resource.id)):
        n += q.enqueue("resource", {"id": rid}, priority=2)
    return {"queued": n}
