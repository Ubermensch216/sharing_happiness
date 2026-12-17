from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..codes import mask_rrn
from ..db.kv import get_setting, set_setting
from ..db.models import Setting
from . import catalog

DEFAULT_WEIGHTS = {"need": 0.30, "urgency": 0.25, "vulnerability": 0.20, "fairness": 0.15, "proximity": 0.10}

DEFAULTS: dict[str, Any] = {
    "cooldown_months": 3,                 # 기본 쿨다운(개월)
    "cooldown_by_type": {},               # {"MF": 1, "HS": 6} 유형별 덮어쓰기
    "max_monthly_allocations": 2,         # 한 사람이 한 달에 받을 수 있는 최대 배부 건수
    "weights": DEFAULT_WEIGHTS,           # 합계 1.0 으로 자동 보정
    "strategy": 0.5,                      # 0=긴급 우선 ↔ 1=공평 분배
    "min_auto_score": 30,                 # 자동 배치가 제안할 최소 점수
    "expiry_soon_days": 14,               # 유통기한 임박 기준
    "stale_stock_days": 7,                # 들어온 뒤 이 일수가 지나도록 남아 있으면 현황에서 경고(자원은 보통 며칠 안에 소진)
    "district_adjacency": [],             # [["괴정1동","괴정2동"], ...]
    "backup_keep": 14,
    "mask_rrn": False,                    # 화면의 주민번호 뒷자리 가리기(감사 로그는 설정과 무관하게 항상 가림)
}


def _normalize_weights(w: dict[str, float]) -> dict[str, float]:
    clean = {k: max(0.0, float(w.get(k, DEFAULT_WEIGHTS[k]))) for k in DEFAULT_WEIGHTS}
    total = sum(clean.values())
    if total <= 0:
        return dict(DEFAULT_WEIGHTS)
    return {k: v / total for k, v in clean.items()}


def get_settings(s: Session) -> dict[str, Any]:
    out = copy.deepcopy(DEFAULTS)
    for row in s.scalars(select(Setting)):
        if row.key in DEFAULTS:
            out[row.key] = row.value
    out["weights"] = _normalize_weights(out["weights"])
    out["protection_classes"] = catalog.protection_raw(s)   # 읽기 전용: 취약도 점수 계산용(편집은 /api/catalog)
    return out


def update_settings(s: Session, patch: dict[str, Any]) -> dict[str, Any]:
    """검증 후 저장. 알 수 없는 키는 무시하고, 잘못된 값은 ValueError."""
    for key, value in patch.items():
        if key not in DEFAULTS:
            continue
        if key == "weights":
            if not isinstance(value, dict):
                raise ValueError("weights 는 객체여야 합니다")
            value = _normalize_weights(value)
        elif key in ("cooldown_months", "max_monthly_allocations", "expiry_soon_days", "stale_stock_days", "backup_keep", "min_auto_score"):
            value = int(value)
            minimum = 1 if key == "max_monthly_allocations" else 0
            if value < minimum:
                raise ValueError(f"{key} 값이 올바르지 않습니다 (최소 {minimum})")
        elif key == "strategy":
            value = float(value)
            if not 0.0 <= value <= 1.0:
                raise ValueError("strategy 는 0~1 입니다")
        elif key == "cooldown_by_type":
            valid_types = set(catalog.type_codes(s))
            if not isinstance(value, dict) or any(k not in valid_types or int(v) < 0 for k, v in value.items()):
                raise ValueError("cooldown_by_type 형식이 올바르지 않습니다")
            value = {k: int(v) for k, v in value.items()}
        elif key == "district_adjacency":
            value = [[str(a), str(b)] for a, b in value]
        elif key == "mask_rrn" and not isinstance(value, bool):
            raise ValueError("mask_rrn 은 true/false 여야 합니다")
        set_setting(s, key, value)
    s.flush()
    return get_settings(s)


def rrn_formatter(s: Session) -> Callable[[Any], str]:
    """화면에 내보낼 주민번호 모양. 마스킹 설정이 켜져 있으면 뒷자리를 가리고, 아니면 원문 그대로."""
    if get_setting(s, "mask_rrn", DEFAULTS["mask_rrn"]):
        return mask_rrn
    return lambda v: str(v) if v else ""


def cooldown_for(settings: dict[str, Any], type_code: str) -> int:
    return int(settings["cooldown_by_type"].get(type_code, settings["cooldown_months"]))
