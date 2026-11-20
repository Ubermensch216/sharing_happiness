"""Setting 키-값 테이블 공용 조회/저장 헬퍼."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import Setting


def get_setting(s: Session, key: str, default: Any = None) -> Any:
    row = s.get(Setting, key)
    return default if row is None else row.value


def set_setting(s: Session, key: str, value: Any, *, flush: bool = False) -> None:
    row = s.get(Setting, key)
    if row is None:
        s.add(Setting(key=key, value=value))
    else:
        row.value = value
    if flush:
        s.flush()
