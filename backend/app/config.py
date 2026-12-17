"""환경 설정. 환경변수(HAPPY_*)로 덮어쓸 수 있다."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]          # 프로젝트 루트 (sharing_happiness)
DATA_DIR = Path(os.environ.get("HAPPY_DATA_DIR", BASE_DIR / "var"))
DB_PATH = Path(os.environ.get("HAPPY_DB", DATA_DIR / "happiness.db"))
BACKUP_DIR = Path(os.environ.get("HAPPY_BACKUP_DIR", DATA_DIR / "backups"))
BACKUP_KEEP = int(os.environ.get("HAPPY_BACKUP_KEEP", "14"))
RRN_KEY_FILE = os.environ.get("HAPPY_RRN_KEY_FILE", "")
DEV_MODE = os.environ.get("HAPPY_DEV", "0") == "1"       # 1이면 Vite 개발 서버(5173) CORS/Origin 허용
# 프로그램 업데이트를 받아 오는 공개 저장소. 로그인 없이 받는다.
UPDATE_REPO = os.environ.get("HAPPY_UPDATE_REPO", "https://github.com/Ubermensch216/sharing_happiness.git")
FRONTEND_DIST = Path(os.environ.get("HAPPY_FRONTEND_DIST", BASE_DIR / "frontend" / "dist"))

OLLAMA_URL = os.environ.get("HAPPY_OLLAMA_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.environ.get("HAPPY_LLM_MODEL", "gemma4:e2b")
EMBED_MODEL = os.environ.get("HAPPY_EMBED_MODEL", "bge-m3:latest")
LLM_TIMEOUT = float(os.environ.get("HAPPY_LLM_TIMEOUT", "60"))
EMBED_TIMEOUT = float(os.environ.get("HAPPY_EMBED_TIMEOUT", "30"))
AI_ENABLED = os.environ.get("HAPPY_AI", "1") != "0"      # 0이면 AI 완전 비활성(규칙 엔진만)

PROMPT_VERSION = "v1"
SCORE_VERSION = "s1"


def today() -> date:
    """기준일. HAPPY_TODAY=YYYY-MM-DD 로 고정 가능(테스트·시연용)."""
    v = os.environ.get("HAPPY_TODAY")
    return date.fromisoformat(v) if v else date.today()


def default_month(month: str | None = None) -> str:
    return month or today().strftime("%Y-%m")
