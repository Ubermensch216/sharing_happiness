"""표 기반 관리 화면용 CRUD 라우터 통합(대상자·요청·자원·기탁자·배부)."""
from __future__ import annotations

from fastapi import APIRouter

from . import manage_allocations, manage_persons, manage_requests, manage_resources

router = APIRouter(prefix="/api", tags=["manage"])
for _sub in (manage_persons.router, manage_requests.router, manage_resources.router, manage_allocations.router):
    router.include_router(_sub)
