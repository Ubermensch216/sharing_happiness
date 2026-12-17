"""SQLite 자동 백업(온라인 backup API). 최근 N개만 보관."""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime
from pathlib import Path

from .. import config

_last = 0.0


def _configured_keep(db_path: Path) -> int:
    """DB 설정(backup_keep)을 우선 사용하고, 없거나 읽지 못하면 config.BACKUP_KEEP."""
    try:
        con = sqlite3.connect(str(db_path))
        try:
            row = con.execute("SELECT value FROM setting WHERE key='backup_keep'").fetchone()
            if row and row[0] is not None:
                val = int(str(row[0]).strip('"'))
                if val >= 1:
                    return val
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        pass
    return config.BACKUP_KEEP


def make_backup(db_path: Path | None = None, reason: str = "auto", keep: int | None = None,
                min_interval: float = 0.0, backup_dir: Path | None = None) -> Path | None:
    """백업 파일 경로를 반환. DB 가 없거나 간격 미충족이면 None."""
    global _last
    db_path = Path(db_path or config.DB_PATH)
    backup_dir = Path(backup_dir or config.BACKUP_DIR)
    if not db_path.exists() or str(db_path) == ":memory:":
        return None
    now = time.monotonic()
    if min_interval and now - _last < min_interval:
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / f"happiness_{datetime.now():%Y%m%d_%H%M%S}_{reason}.db"
    src = sqlite3.connect(str(db_path))
    try:
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    _last = now
    effective_keep = keep if keep is not None else _configured_keep(db_path)
    prune(backup_dir, effective_keep)
    return dest


def prune(backup_dir: Path, keep: int) -> int:
    files = sorted(backup_dir.glob("happiness_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    removed = 0
    for f in files[keep:]:
        f.unlink(missing_ok=True)
        removed += 1
    return removed


def list_backups(backup_dir: Path | None = None) -> list[dict]:
    d = Path(backup_dir or config.BACKUP_DIR)
    if not d.exists():
        return []
    files = sorted(d.glob("happiness_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": f.name, "size": f.stat().st_size, "at": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")}
            for f in files]
