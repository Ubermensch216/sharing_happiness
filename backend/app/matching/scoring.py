"""적합도 점수: 5요소(0~1) 가중합 × 100, 요소별 기여도를 함께 반환한다.

필요 적합도 : 세부분류 일치 1.0 / 유형만 일치 0.6 (+ 임베딩 유사도로 0.6~1.0 보정)
긴급도      : AI urgency(1~5) 정규화 × 0.6 + 대기일수(60일 만점) × 0.4
취약도      : 보호구분(기초 1.0/차상위 0.6/일반 0.3) + 취약태그 가산(최대 +0.2)
공평성      : 최근 12개월 수혜 금액·횟수가 평균보다 적을수록 높음
근접성      : 기탁자 행정동 ↔ 대상자 행정동 (동일 1.0 / 인접 0.6 / 기타 0.3 / 불명 0.5)
"""
from __future__ import annotations

from dataclasses import dataclass

from ..ai.vectors import dot, sim_to_need
from ..codes import PROTECTION_WEIGHT
from ..db.models import Request, Resource
from .context import MatchContext
from .eligibility import request_categories, request_types

FACTORS = ("need", "urgency", "vulnerability", "fairness", "proximity")


def effective_weights(settings: dict, strategy: float | None = None) -> dict[str, float]:
    """strategy: 0=긴급 우선 ↔ 1=공평 분배. 0.5 는 설정 가중치 그대로."""
    w = dict(settings["weights"])
    s = settings["strategy"] if strategy is None else strategy
    t = (s - 0.5) * 2          # -1 ~ +1
    delta = 0.15 * t
    w["urgency"] = max(0.0, w["urgency"] - delta * 0.6)
    w["vulnerability"] = max(0.0, w["vulnerability"] - delta * 0.4)
    w["fairness"] = max(0.0, w["fairness"] + delta)
    total = sum(w.values())
    return {k: v / total for k, v in w.items()}


@dataclass
class ReqFactors:
    urgency: float
    vulnerability: float
    fairness: float
    wait_days: int
    categories: set[str]
    types: set[str]


def request_factors(ctx: MatchContext, req: Request) -> ReqFactors:
    person = ctx.persons[req.person_id]
    wait = (ctx.today - req.requested_at).days if req.requested_at else 0
    wait = max(0, wait)
    u = (((req.ai_urgency or 3) - 1) / 4.0) * 0.6 + min(wait / 60.0, 1.0) * 0.4
    tags = req.ai_tags or []
    pw = {p["name"]: p["weight"] for p in ctx.settings.get("protection_classes") or []} or PROTECTION_WEIGHT
    vul = min(1.0, pw.get(person.protection_class, 0.3) + min(0.2, 0.1 * len(tags)))
    # 공평성: 평균 대비 수혜가 적을수록 1에 가깝다
    amt, cnt = ctx.amount_12m.get(person.id, 0.0), ctx.count_12m.get(person.id, 0)
    fa = 1.0 - min(1.0, amt / (2 * ctx.mean_amount)) if ctx.mean_amount > 0 else 1.0
    fc = 1.0 - min(1.0, cnt / (2 * ctx.mean_count)) if ctx.mean_count > 0 else 1.0
    return ReqFactors(u, vul, 0.5 * fa + 0.5 * fc, wait, request_categories(req), request_types(req))


def proximity(ctx: MatchContext, person_district: str, res: Resource) -> float:
    dd = ctx.donor_district(res)
    if not dd or not person_district:
        return 0.5
    if dd == person_district:
        return 1.0
    if frozenset((dd, person_district)) in ctx.adjacency:
        return 0.6
    return 0.3


def need_fit(ctx: MatchContext, req: Request, res: Resource, rf: ReqFactors) -> tuple[float, bool, float | None]:
    """(필요 적합도, 세부분류 일치 여부, 코사인)"""
    if res.type not in rf.types:
        return 0.0, False, None
    res_cats = {res.category, res.ai_category} - {"", None}
    cat_match = bool(rf.categories & res_cats) and not all(c.endswith("_ETC") for c in rf.categories & res_cats)
    cos = None
    rv, sv = ctx.req_vec.get(req.id), ctx.res_vec.get(res.id)
    if rv is not None and sv is not None:
        cos = dot(rv, sv)
    if cat_match:
        return 1.0, True, cos
    sim = sim_to_need(cos) if cos is not None else 0.0
    return 0.6 + 0.4 * sim, False, cos


def score_pair(ctx: MatchContext, req: Request, res: Resource, weights: dict[str, float],
               rf: ReqFactors | None = None) -> dict:
    rf = rf or request_factors(ctx, req)
    person = ctx.persons[req.person_id]
    need, cat_match, cos = need_fit(ctx, req, res, rf)
    x = {"need": need, "urgency": rf.urgency, "vulnerability": rf.vulnerability,
         "fairness": rf.fairness, "proximity": proximity(ctx, person.district, res)}
    contrib = {k: round(100.0 * weights[k] * x[k], 2) for k in FACTORS}
    total = round(sum(contrib.values()), 2)
    chips = _chips(rf, person.protection_class, x, cat_match, contrib)
    return {"score": total, "factors": {k: round(v, 3) for k, v in x.items()}, "contrib": contrib,
            "category_match": cat_match, "cosine": None if cos is None else round(cos, 3), "chips": chips}


_PERSON_FACTORS = ("vulnerability", "fairness", "proximity")


def person_base_factors(ctx: MatchContext, person_id: int) -> tuple[float, float]:
    """요청 없는 일반 대상자의 (취약도, 공평성) 기본 점수 요소(0~1)."""
    person = ctx.persons[person_id]
    pw = {p["name"]: p["weight"] for p in ctx.settings.get("protection_classes") or []} or PROTECTION_WEIGHT
    disability_bonus = 0.1 if (person.disability_type or "").strip() else 0.0
    vul = min(1.0, pw.get(person.protection_class, 0.3) + disability_bonus)
    amt, cnt = ctx.amount_12m.get(person.id, 0.0), ctx.count_12m.get(person.id, 0)
    fa = 1.0 - min(1.0, amt / (2 * ctx.mean_amount)) if ctx.mean_amount > 0 else 1.0
    fc = 1.0 - min(1.0, cnt / (2 * ctx.mean_count)) if ctx.mean_count > 0 else 1.0
    return vul, 0.5 * fa + 0.5 * fc


def score_person(ctx: MatchContext, person_id: int, res: Resource, weights: dict[str, float]) -> dict:
    """일반 배분용 3요소(취약도·공평성·근접성) 가중치 정규화 적합도."""
    person = ctx.persons[person_id]
    vul, fairness = person_base_factors(ctx, person_id)
    prox = proximity(ctx, person.district, res)
    x = {"need": 0.0, "urgency": 0.0, "vulnerability": vul, "fairness": fairness, "proximity": prox}
    w_sum = sum(weights.get(k, 0.0) for k in _PERSON_FACTORS)
    gw = {k: (weights.get(k, 0.0) / w_sum if w_sum > 0 else 1.0 / len(_PERSON_FACTORS)) for k in _PERSON_FACTORS}
    contrib = {k: (round(100.0 * gw[k] * x[k], 2) if k in gw else 0.0) for k in FACTORS}
    total = round(sum(contrib.values()), 2)
    vul_label = f"{person.protection_class} · 장애" if (person.disability_type or "").strip() else person.protection_class
    chips = _chips(None, vul_label, x, False, contrib, keys=_PERSON_FACTORS)
    return {"score": total, "factors": {k: round(v, 3) for k, v in x.items()}, "contrib": contrib,
            "category_match": False, "cosine": None, "chips": chips}


def _chips(rf: ReqFactors | None, protection: str, x: dict[str, float], cat_match: bool,
           contrib: dict[str, float], keys: tuple[str, ...] = FACTORS) -> list[dict]:
    """기여도 상위 3개를 사람이 읽는 설명 칩으로."""
    cand = []
    for k in keys:
        if k == "need":
            label = "세부분류 일치" if cat_match else ("유형 일치" if x["need"] >= 0.6 else "유형 불일치")
        elif k == "urgency":
            label = f"{rf.wait_days}일 대기" if rf else "즉시 배정"
        elif k == "vulnerability":
            label = protection
        elif k == "fairness":
            label = "최근 수혜 적음" if x["fairness"] >= 0.7 else "수혜 이력 있음"
        else:
            label = "같은 동네" if x["proximity"] >= 1.0 else ("인접 동네" if x["proximity"] >= 0.6 else "먼 동네")
        cand.append((contrib[k], k, label))
    cand.sort(reverse=True)
    return [{"key": k, "label": label, "points": c} for c, k, label in cand[:3]]
