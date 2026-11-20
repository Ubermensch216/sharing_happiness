"""임베딩 벡터 직렬화(float32 BLOB, L2 정규화)와 코사인 유틸 — 순수 표준 라이브러리 구현."""
from __future__ import annotations

import math
import operator
import sys
from array import array
from collections.abc import Sequence

Vector = array


def _to_f32(vec: Sequence[float] | Vector) -> Vector:
    return vec if isinstance(vec, array) and vec.typecode == "f" else array("f", vec)


def normalize(vec: Sequence[float] | Vector) -> Vector:
    v = _to_f32(vec)
    n = math.sqrt(sum(map(operator.mul, v, v)))
    if n > 0.0:
        inv = 1.0 / n
        return array("f", (x * inv for x in v))
    return array("f", v)


def dot(a: Vector, b: Vector) -> float:
    return float(sum(map(operator.mul, a, b)))


def to_blob(vec: Sequence[float] | Vector) -> bytes:
    v = normalize(vec)
    if sys.byteorder == "big":
        v.byteswap()
    return v.tobytes()


def from_blob(b: bytes | None) -> Vector | None:
    if not b:
        return None
    v = array("f")
    v.frombytes(b)
    if sys.byteorder == "big":
        v.byteswap()
    return v


def sim_to_need(cos: float) -> float:
    """코사인 유사도(−1~1)를 0~1 적합도로 환산. bge-m3 에서 0.3 미만은 사실상 무관."""
    return float(min(1.0, max(0.0, (cos - 0.3) / 0.5)))
