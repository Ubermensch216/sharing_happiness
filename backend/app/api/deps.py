from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session


def get_db(request: Request) -> Iterator[Session]:
    """요청마다 세션 1개. 커밋은 변경이 있는 엔드포인트가 명시적으로 수행한다(응답 전 확정 보장)."""
    sf = request.app.state.session_factory
    with sf() as s:
        try:
            yield s
        except Exception:
            s.rollback()
            raise


def actor(request: Request) -> str:
    """암호 하나를 함께 쓰고 사용자 계정이 없으므로 감사로그 작성자는 접속 IP."""
    host = request.client.host if request.client else "local"
    return "local" if host in ("127.0.0.1", "::1", "testclient") else host
