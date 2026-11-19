"""후보 산출: 자격 필터 + 점수를 합쳐 드래그 시작 시 즉시(<100ms) 응답한다."""
from __future__ import annotations

from ..db.models import Request, Resource
from . import eligibility as el
from .context import MatchContext
from .scoring import effective_weights, request_factors, score_pair


def _pair(ctx: MatchContext, req: Request, res: Resource, weights, rf=None) -> dict:
    violations = el.check(ctx, req, res)
    sc = score_pair(ctx, req, res, weights, rf)
    return {
        "request_id": req.id, "person_id": req.person_id, "resource_id": res.id,
        "eligible": not violations,
        "overridable": all(v.overridable for v in violations),
        "violations": [v.to_dict() for v in violations],
        **sc,
    }


def candidates_for_resource(ctx: MatchContext, resource_id: int, strategy: float | None = None) -> list[dict]:
    res = ctx.resources[resource_id]
    w = effective_weights(ctx.settings, strategy)
    out = []
    for req in ctx.requests.values():
        out.append(_pair(ctx, req, res, w, request_factors(ctx, req)))
    # 적격 먼저, 그 안에서 점수 내림차순. 부적격은 예외 허용 가능한 것 먼저.
    out.sort(key=lambda c: (not c["eligible"], not c["overridable"], -c["score"], c["request_id"]))
    return out


def candidates_for_request(ctx: MatchContext, request_id: int, strategy: float | None = None) -> list[dict]:
    req = ctx.requests[request_id]
    w = effective_weights(ctx.settings, strategy)
    rf = request_factors(ctx, req)
    out = [_pair(ctx, req, res, w, rf) for res in ctx.resources.values()]
    out.sort(key=lambda c: (not c["eligible"], not c["overridable"], -c["score"], c["resource_id"]))
    return out


def evaluate_pair(ctx: MatchContext, request_id: int, resource_id: int, strategy: float | None = None) -> dict:
    req, res = ctx.requests[request_id], ctx.resources[resource_id]
    return _pair(ctx, req, res, effective_weights(ctx.settings, strategy))
