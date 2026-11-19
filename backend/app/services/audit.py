from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..db.models import AuditLog


def log(s: Session, action: str, entity: str = "", entity_id: int | None = None,
        before: Any = None, after: Any = None, actor: str = "local") -> None:
    s.add(AuditLog(actor=actor, action=action, entity=entity, entity_id=entity_id, before=before, after=after))
