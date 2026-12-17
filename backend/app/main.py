"""FastAPI 진입점. 프런트(dist)가 있으면 같은 서버에서 정적 서빙한다."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from . import config
from .ai.queue import AiQueue
from .api import ai_routes, auth, board, branding, catalog, data_io, manage, system, update
from .db import session as dbs
from .services import backup
from .services.update import Updater

log = logging.getLogger("happiness")

_NO_CACHE = {"Cache-Control": "no-cache"}
_MISSING_FRONTEND_HTML = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>행복나눔 - 화면 파일 없음</title>
<style>body{{font-family:'Malgun Gothic',sans-serif;max-width:40rem;margin:4rem auto;padding:0 1rem;line-height:1.7}}code{{background:#eee;padding:.1em .4em;border-radius:4px}}</style></head>
<body><h1>화면 파일을 찾을 수 없습니다</h1>
<p>서버는 정상 실행 중이지만 화면 파일(<code>{path}</code>)이 아직 빌드되지 않았습니다.</p>
<p><code>setup.bat</code> 을 실행(또는 <code>frontend</code> 폴더에서 <code>npm run build</code>)한 뒤 이 페이지를 새로고침하세요.</p></body></html>"""


class _HashedAssets(StaticFiles):
    """assets 파일명에는 내용 해시가 들어 있어 내용이 바뀌면 이름도 바뀐다 → 오래 캐시해도 안전."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code == 200:
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return resp


def create_app(session_factory: sessionmaker | None = None, start_ai: bool | None = None,
               frontend_dist: Path | None = None, require_auth: bool = True) -> FastAPI:
    """require_auth=False 는 테스트 전용(로그인 없이 API 호출)."""
    sf = session_factory or dbs.SessionLocal
    ai_on = config.AI_ENABLED if start_ai is None else start_ai

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if session_factory is None:
            dbs.init_db(dbs.engine)
            try:
                backup.make_backup(reason="startup")
            except Exception:  # noqa: BLE001 - 백업 실패가 서비스 시작을 막지 않게
                log.exception("startup backup failed")
        queue = None
        if ai_on:
            queue = AiQueue(sf)
            await queue.start()
            app.state.ai_queue = queue
            queue.enqueue_pending()
        yield
        if queue:
            await queue.stop()

    # API 문서 화면은 끈다(로그인 밖에 API 목록을 내놓지 않는다).
    app = FastAPI(title="행복나눔 AI 매칭 서비스", version="1.0.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.session_factory = sf
    app.state.ai_queue = None
    app.state.require_auth = require_auth
    app.state.updater = Updater()    # 켜질 때의 커밋을 기억해 '재실행 필요'를 판단한다
    app.middleware("http")(auth.guard)
    # 개발 서버(Vite, HAPPY_DEV=1) 전용. 운영은 같은 오리진에서 서빙하므로 CORS 를 열지 않는다.
    if config.DEV_MODE:
        app.add_middleware(CORSMiddleware, allow_origins=sorted(auth.DEV_ORIGINS),
                           allow_methods=["*"], allow_headers=["*"])
    for r in (auth.router, system.router, branding.router, catalog.router, board.router, manage.router, data_io.router, ai_routes.router, update.router):
        app.include_router(r)

    dist = Path(frontend_dist) if frontend_dist else config.FRONTEND_DIST
    if (dist / "index.html").exists():
        if (dist / "assets").exists():
            app.mount("/assets", _HashedAssets(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                from fastapi import HTTPException
                raise HTTPException(404)
            f = (dist / full_path).resolve()
            if full_path and dist.resolve() in f.parents and f.is_file():
                return FileResponse(f, headers=_NO_CACHE)
            # index.html 은 항상 재검증: 화면을 다시 빌드하면 assets 파일명(해시)이 바뀌므로, 옛 index.html 이
            # 캐시되어 있으면 이미 사라진 파일을 찾느라 빈 화면이 된다.
            return FileResponse(dist / "index.html", headers=_NO_CACHE)
    else:
        @app.get("/", include_in_schema=False)
        def missing_frontend() -> HTMLResponse:
            return HTMLResponse(_MISSING_FRONTEND_HTML.format(path=dist), status_code=503)
    return app


app = create_app()
