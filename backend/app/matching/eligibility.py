"""자격 필터(하드 제약). 위반은 거부하지 않고 '사유 코드 + 메시지'로 반환한다.
overridable=True 인 위반은 현장 판단으로 사유 입력 후 예외 배정 가능, False 는 물리적으로 불가능한 경우."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

from ..db.models import Request, Resource
from ..services.settings import cooldown_for
from .context import MatchContext, add_months, is_dropped, is_member, months_between


@dataclass
class Violation:
    code: str
    message: str
    overridable: bool = True

    def to_dict(self) -> dict:
        return asdict(self)


def request_types(req: Request) -> set[str]:
    """요청이 충족 가능한 유형 집합: 등록 유형 ∪ AI/규칙이 추출한 needs 유형."""
    types = {req.type} if req.type else set()
    if req.ai_status in ("done", "fallback") and req.ai_needs:
        types |= {n.get("type") for n in req.ai_needs if n.get("type")}
    return types


def request_categories(req: Request) -> set[str]:
    cats = set()
    if req.category:
        cats.add(req.category)
    if req.ai_needs:
        cats |= {n.get("category") for n in req.ai_needs if n.get("category")}
    return cats


def active_cooldown(ctx: MatchContext, person_id: int, type_code: str) -> tuple[date, date, int] | None:
    """대상자가 해당 유형 쿨다운 기간 내이면 (최근 수혜일, 다음 가능일, 남은 개월) 반환."""
    months = cooldown_for(ctx.settings, type_code)
    if months <= 0:
        return None
    latest: date | None = None
    for typ, d, _amt in ctx.done_hist.get(person_id, ()):
        if typ == type_code and d is not None and months_between(d, ctx.today) < months:
            if latest is None or d > latest:
                latest = d
    if latest is None:
        return None
    avail = add_months(latest, months)
    left = max(1, months - months_between(latest, ctx.today))
    return latest, avail, left


def _check_person_identity(ctx: MatchContext, pid: int, v: list[Violation]) -> None:
    p = ctx.persons.get(pid)
    if p is None:
        v.append(Violation("PERSON_NOT_FOUND", "대상자를 찾을 수 없습니다", overridable=False))
        return
    if is_dropped(p):
        v.append(Violation("PERSON_DROPPED", "명단 제외된 대상자입니다(자원 연계 제외). 대상자 관리에서 복원하세요", overridable=False))
    if is_member(p):
        v.append(Violation("PERSON_MEMBER", "가구원은 대상자가 아닙니다. 가구주 앞으로 요청·배부하세요", overridable=False))


def _check_person_limits_and_stock(ctx: MatchContext, pid: int, res: Resource, v: list[Violation]) -> None:
    st = ctx.settings
    # 쿨다운 (person_id 기준, 유형별 기간)
    cd = active_cooldown(ctx, pid, res.type)
    if cd is not None:
        latest, avail, left = cd
        v.append(Violation("COOLDOWN", f"{latest:%m/%d} 동일유형 수혜 · 쿨다운 {left}개월 남음 ({avail:%Y-%m-%d}부터)"))
    if ctx.draft_by_person_type.get((pid, res.type)):
        v.append(Violation("DUPLICATE_TYPE_DRAFT", "같은 유형 초안이 이미 있습니다"))

    # 월 최대 배부 (확정 + 현재 초안 포함)
    cap = int(st["max_monthly_allocations"])
    if ctx.person_month_count(pid) >= cap:
        v.append(Violation("MONTH_LIMIT", f"{ctx.month} 월 최대 {cap}건에 도달"))

    # 재고 (초안 반영 실시간 잔여)
    if ctx.stock_left(res.id) <= 0:
        v.append(Violation("NO_STOCK", "남은 재고가 없습니다", overridable=False))

    # 유통기한
    if res.expires_at is not None and res.expires_at < ctx.today:
        v.append(Violation("EXPIRED", f"유통기한 만료 ({res.expires_at:%Y-%m-%d})", overridable=False))


def check(ctx: MatchContext, req: Request, res: Resource) -> list[Violation]:
    v: list[Violation] = []
    pid = req.person_id
    _check_person_identity(ctx, pid, v)
    if req.status not in ("open", "matched"):
        v.append(Violation("REQUEST_CLOSED", "이미 처리된 요청입니다", overridable=False))
    if ctx.draft_by_request.get(req.id):
        v.append(Violation("REQUEST_DRAFTED", "이미 이 요청에 초안이 배정되어 있습니다"))
    if res.type not in request_types(req):
        v.append(Violation("TYPE_MISMATCH", "요청 유형과 자원 유형이 다릅니다"))
    _check_person_limits_and_stock(ctx, pid, res, v)
    return v


def check_person(ctx: MatchContext, person_id: int, res: Resource) -> list[Violation]:
    """요청 없는 일반 배분용 자격 필터(대상자 적격성·쿨다운·중복·월 한도·재고·유통기한)."""
    v: list[Violation] = []
    _check_person_identity(ctx, person_id, v)
    _check_person_limits_and_stock(ctx, person_id, res, v)
    return v


def expiry_days(ctx: MatchContext, res: Resource) -> int | None:
    return (res.expires_at - ctx.today).days if res.expires_at else None


def is_expiring_soon(ctx: MatchContext, res: Resource) -> bool:
    d = expiry_days(ctx, res)
    return d is not None and 0 <= d <= int(ctx.settings["expiry_soon_days"])
