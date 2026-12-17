"""후보 산출: 자격 필터 + 점수를 합쳐 드래그 시작 시 즉시(<100ms) 응답한다."""
from __future__ import annotations

from collections.abc import Callable

from ..db.models import Request, Resource
from . import eligibility as el
from .context import MatchContext
from .scoring import effective_weights, request_factors, score_pair, score_person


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
    out = [_pair(ctx, req, res, w, request_factors(ctx, req)) for req in ctx.requests.values()]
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


def evaluate_person_pair(ctx: MatchContext, person_id: int, resource_id: int, strategy: float | None = None) -> dict:
    """도움 요청이 없는 대상자와 자원의 일반 배분 자격·적합도 평가."""
    res = ctx.resources[resource_id]
    violations = el.check_person(ctx, person_id, res)
    sc = score_person(ctx, person_id, res, effective_weights(ctx.settings, strategy))
    return {
        "request_id": None, "person_id": person_id, "resource_id": resource_id,
        "eligible": not violations,
        "overridable": all(v.overridable for v in violations),
        "violations": [v.to_dict() for v in violations],
        **sc,
    }


def candidates_for_person(ctx: MatchContext, person_id: int, strategy: float | None = None) -> list[dict]:
    """일반 대상자 1명 기준으로 보유 자원 전체를 일반 배분 규칙·가중치 순으로 평가·정렬."""
    w = effective_weights(ctx.settings, strategy)
    out = []
    for res in ctx.resources.values():
        violations = el.check_person(ctx, person_id, res)
        sc = score_person(ctx, person_id, res, w)
        out.append({
            "request_id": None, "person_id": person_id, "resource_id": res.id,
            "eligible": not violations,
            "overridable": all(v.overridable for v in violations),
            "violations": [v.to_dict() for v in violations],
            **sc,
        })
    out.sort(key=lambda c: (not c["eligible"], not c["overridable"], -c["score"], c["resource_id"]))
    return out


def preview_for_request(ctx: MatchContext, req: Request, serialize_resource: Callable[[Resource], dict], *,
                        is_existing_request: bool, browse_mode: bool, strategy: float | None = None) -> dict:
    """지원 상담 화면용 보유 자원 전체 실시간 적합도·자격 시뮬레이션."""
    has_type_filter = bool(el.request_types(req))
    use_person_scoring = (not is_existing_request) and (not has_type_filter)
    w = effective_weights(ctx.settings, strategy)
    rf = None if use_person_scoring else request_factors(ctx, req)
    items: list[dict] = []
    for res in ctx.resources.values():
        if res.qty_remaining <= 0 and not ctx.draft_qty_by_resource.get(res.id):
            continue
        if use_person_scoring:
            violations = el.check_person(ctx, req.person_id, res)
            sc = score_person(ctx, req.person_id, res, w)
        else:
            violations = el.check(ctx, req, res)
            sc = score_pair(ctx, req, res, w, rf)
        items.append({
            "resource": serialize_resource(res),
            "eligible": not violations,
            "overridable": all(v.overridable for v in violations),
            "violations": [v.to_dict() for v in violations],
            **sc,
        })

    if browse_mode:
        # 대상자·유형 미지정 상태: 배분 가능(재고>0 & 미만료) 우선 → 유통기한 임박순 → 잔여 수량 많은 순
        items.sort(key=lambda x: (
            not (x["resource"]["qty_free"] > 0 and not x["resource"]["expired"]),
            not x["resource"]["expiring_soon"],
            x["resource"]["expiry_days"] if x["resource"]["expiry_days"] is not None else 99999,
            -x["resource"]["qty_free"],
            x["resource"]["id"],
        ))
    else:
        items.sort(key=lambda x: (
            not x["eligible"],
            not x["overridable"],
            -x["score"],
            not x["resource"]["expiring_soon"],
            x["resource"]["id"],
        ))
    return {
        "month": ctx.month,
        "mode": "browse" if browse_mode else "match",
        "matched_types": sorted(t for t in el.request_types(req) if t),
        "summary": {
            "eligible": sum(1 for x in items if x["eligible"]),
            "overridable": sum(1 for x in items if not x["eligible"] and x["overridable"]),
            "total": len(items),
        },
        "items": items,
    }
