"""엑셀 가져오기/내보내기, 이관 리포트."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request as HttpRequest, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import config
from ..ai import assist
from ..ai.ollama_client import active_client
from ..ai.queue import ollama_slot
from ..io import excel_export, excel_import
from ..services import audit, backup
from .deps import actor, get_db

router = APIRouter(prefix="/api/io", tags=["io"])

MAX_UPLOAD = 20 * 1024 * 1024


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "파일이 너무 큽니다 (최대 20MB)")
    if not (file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(415, "엑셀(.xlsx) 파일만 가져올 수 있습니다")
    return data


@router.post("/preview")
async def preview_excel(file: UploadFile = File(...), kind: str | None = Form(None), db: Session = Depends(get_db)):
    """가져오기 전 미리보기. 알려진 헤더는 기존 매핑표로 처리하고, 모르는 헤더만 AI가 필드를 추천한다(사용자가 확인).
    대상자 명부는 현재 대상자와 비교한 결과(diff: 추가·변경·복원·없어짐)를 함께 돌려준다(DB 는 바꾸지 않음)."""
    data = await _read_upload(file)
    try:
        pv = excel_import.preview_file(data, kind or None, db)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"엑셀을 읽을 수 없습니다: {e}") from e
    fields = [f["field"] for f in pv["fields"]]
    if pv["unmapped_headers"]:
        async with ollama_slot():
            pv["suggestions"] = await assist.suggest_headers(active_client(), pv["unmapped_headers"], fields)
    else:
        pv["suggestions"] = {"source": "none", "suggestions": {}, "unmapped": []}
    cols = pv.pop("column_values", {})
    sug = pv["suggestions"]["suggestions"]
    for h in [h for h, f in sug.items() if not excel_import.field_accepts(f, cols.get(h, []))]:
        del sug[h]                                      # 예: 메모 열을 '월'에 연결하자는 추천은 값이 날짜가 아니므로 제거
        pv["suggestions"]["unmapped"] = [*pv["suggestions"].get("unmapped", []), h]
    pv["sample"] = [{k: (str(v) if v is not None else "") for k, v in r.items()} for r in pv["sample"]]
    return pv


@router.post("/import")
async def import_excel(request: HttpRequest, file: UploadFile = File(...), kind: str | None = Form(None),
                       mapping: str | None = Form(None), drop_scope: str = Form("none"),
                       expected_missing: int | None = Form(None), db: Session = Depends(get_db)):
    """drop_scope(대상자 명부 전용): none=없어진 대상자는 알리기만 | districts=파일에 있는 관리행정동 소속만 명단 제외 |
    all=모두 명단 제외. none 이 아니면 미리보기에서 본 인원(expected_missing)이 일치해야 적용된다."""
    data = await _read_upload(file)
    try:
        extra = json.loads(mapping) if mapping else None
        if extra is not None and not isinstance(extra, dict):
            raise ValueError("mapping 은 {헤더: 필드} 객체여야 합니다")
    except (json.JSONDecodeError, ValueError) as e:
        raise HTTPException(422, f"mapping 형식 오류: {e}") from e
    backup.make_backup(reason="before-import")          # 가져오기 전 안전 백업
    try:
        result = excel_import.import_file(db, data, kind or None, extra, drop_scope=drop_scope,
                                          expected_missing=expected_missing)
    except excel_import.RosterConfirmError as e:
        db.rollback()
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # noqa: BLE001  손상된 파일 등
        db.rollback()
        raise HTTPException(422, f"엑셀을 읽을 수 없습니다: {e}") from e
    # 감사 로그에는 건수만 남긴다(행별 오류·경고 목록은 응답으로만 돌려준다)
    audit.log(db, "import", "excel", None, after={k: v for k, v in result.items()
                                                  if isinstance(v, (int, str)) or k == "applied_mapping"},
              actor=actor(request))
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
