"""간단한 스키마 버전 관리. 컬럼 추가 등이 필요하면 MIGRATIONS 에 (버전, 함수) 를 추가한다."""
from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session

from .models import Setting

MIGRATIONS: list[tuple[int, Callable[[Session], None]]] = []


def run_migrations(s: Session, target: int) -> None:
    row = s.get(Setting, "schema_version")
    current = int(row.value) if row else 0
    for ver, fn in MIGRATIONS:
        if current < ver <= target:
            fn(s)
    if row is None:
        s.add(Setting(key="schema_version", value=target))
    elif current < target:
        row.value = target
