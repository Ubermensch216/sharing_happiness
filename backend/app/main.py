"""FastAPI 진입점. 프런트(dist)가 있으면 같은 서버에서 정적 서빙한다."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from . import config
from .ai.queue import AiQueue
from .api import ai_routes, board, data_io, manage, system
from .db import session as dbs
from .services import backup

log = logging.getLogger("happiness")


def create_app(session_factory: sessionmaker | None = None, start_ai: bool | None = None,
               frontend_dist: Path | None = None) -> FastAPI:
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

    app = FastAPI(title="행복나눔 AI 매칭 서비스", version="1.0.0", lifespan=lifespan)
    app.state.session_factory = sf
    app.state.ai_queue = None
    # 개발 서버(Vite) 전용. 운영은 같은 오리진에서 서빙하므로 CORS 불필요.
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
    for r in (system.router, board.router, manage.router, data_io.router, ai_routes.router):
        app.include_router(r)

    dist = Path(frontend_dist) if frontend_dist else config.FRONTEND_DIST
    if (dist / "index.html").exists():
        if (dist / "assets").exists():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                from fastapi import HTTPException
                raise HTTPException(404)
            f = (dist / full_path).resolve()
            if full_path and dist.resolve() in f.parents and f.is_file():
                return FileResponse(f)
            return FileResponse(dist / "index.html")
    return app


app = create_app()
