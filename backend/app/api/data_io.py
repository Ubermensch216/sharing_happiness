"""엑셀 가져오기/내보내기, 이관 리포트."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request as HttpRequest, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import config
from ..ai import assist
from ..ai.ollama_client import get_client
from ..io import excel_export, excel_import
from ..services import audit, backup
from .deps import actor, get_db

router = APIRouter(prefix="/api/io", tags=["io"])

MAX_UPLOAD = 20 * 1024 * 1024


def _client():
    return get_client() if config.AI_ENABLED else None


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "파일이 너무 큽니다 (최대 20MB)")
    if not (file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(415, "엑셀(.xlsx) 파일만 가져올 수 있습니다")
    return data


@router.post("/preview")
async def preview_excel(file: UploadFile = File(...), kind: str | None = Form(None)):
    """가져오기 전 미리보기. 알려진 헤더는 기존 매핑표로 처리하고, 모르는 헤더만 AI가 필드를 추천한다(사용자가 확인)."""
    data = await _read_upload(file)
    try:
        pv = excel_import.preview_file(data, kind or None)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"엑셀을 읽을 수 없습니다: {e}") from e
    fields = [f["field"] for f in pv["fields"]]
    pv["suggestions"] = (await assist.suggest_headers(_client(), pv["unmapped_headers"], fields)) if pv["unmapped_headers"] else \
        {"source": "none", "suggestions": {}, "unmapped": []}
    cols = pv.pop("column_values", {})
    sug = pv["suggestions"]["suggestions"]
    for h in [h for h, f in sug.items() if not excel_import.field_accepts(f, cols.get(h, []))]:
        del sug[h]                                      # 예: 메모 열을 '월'에 연결하자는 추천은 값이 날짜가 아니므로 제거
        pv["suggestions"]["unmapped"] = [*pv["suggestions"].get("unmapped", []), h]
    pv["sample"] = [{k: (str(v) if v is not None else "") for k, v in r.items()} for r in pv["sample"]]
    return pv


@router.post("/import")
async def import_excel(request: HttpRequest, file: UploadFile = File(...), kind: str | None = Form(None),
                       mapping: str | None = Form(None), db: Session = Depends(get_db)):
    data = await _read_upload(file)
    try:
        extra = json.loads(mapping) if mapping else None
        if extra is not None and not isinstance(extra, dict):
            raise ValueError("mapping 은 {헤더: 필드} 객체여야 합니다")
    except (json.JSONDecodeError, ValueError) as e:
        raise HTTPException(422, f"mapping 형식 오류: {e}") from e
    backup.make_backup(reason="before-import")          # 가져오기 전 안전 백업
    try:
        result = excel_import.import_file(db, data, kind or None, extra)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001  손상된 파일 등
        db.rollback()
        raise HTTPException(422, f"엑셀을 읽을 수 없습니다: {e}") from e
    audit.log(db, "import", "excel", None, after={k: v for k, v in result.items() if k != "unmapped_headers"}, actor=actor(request))
    db.commit()
    queue = getattr(request.app.state, "ai_queue", None)
    queued = queue.enqueue_pending() if queue else 0
    return {**result, "ai_queued": queued, "report": excel_import.build_report(db)}


@router.get("/report")
def report(db: Session = Depends(get_db)):
    return excel_import.build_report(db)


@router.get("/export")
def export(kind: str = "all", month: str | None = None, db: Session = Depends(get_db)):
    kinds = ["beneficiaries", "resources", "allocations"] if kind == "all" else [kind]
    try:
        data = excel_export.build_workbook(db, kinds, month)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, "kind 는 all|beneficiaries|resources|allocations|distribution") from e
    name = f"happiness_{kind}_{config.today():%Y%m%d}.xlsx"
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})
