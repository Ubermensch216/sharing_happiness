"""임베딩 벡터 직렬화(float32 BLOB, L2 정규화)와 코사인 유틸."""
from __future__ import annotations

import numpy as np


def normalize(vec) -> np.ndarray:
    v = np.asarray(vec, dtype=np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def to_blob(vec) -> bytes:
    return normalize(vec).tobytes()


def from_blob(b: bytes | None) -> np.ndarray | None:
    if not b:
        return None
    return np.frombuffer(b, dtype=np.float32)


def sim_to_need(cos: float) -> float:
    """코사인 유사도(−1~1)를 0~1 적합도로 환산. bge-m3 에서 0.3 미만은 사실상 무관."""
    return float(min(1.0, max(0.0, (cos - 0.3) / 0.5)))
