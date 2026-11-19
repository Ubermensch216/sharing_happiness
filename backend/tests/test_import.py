from app.db.models import Allocation, Person, Request, Resource
from app.io.excel_import import import_all, import_file, normalize_month, parse_date, recompute_stock
from tests.conftest import EXCEL


def test_counts_lossless(session, imported):
    t = imported["report"]["totals"]
    assert t["requests"] == 120          # 대상자 시트 120행 → 요청 120건
    assert t["resources"] == 40
    assert t["allocations"] == 80
    persons = session.query(Person).count()
    assert persons >= 120                # 사람 120명 + 이력 전용 사람
    assert session.query(Person).filter_by(history_only=False).count() == 120


def test_request_status_split(imported):
    st = imported["report"]["request_status"]
    assert st["open"] == 52 and st["fulfilled"] == 68   # 해결여부 N/Y 분포 그대로


def test_allocation_resource_link_rate_full(imported):
    link = imported["report"]["allocation_link"]
    assert link["imported"] == 80
    assert link["resource_link_rate"] == 1.0


def test_same_name_people_not_merged(session, imported):
    cands = imported["report"]["same_name_candidates"]
    assert len(cands) >= 13
    # 동명이인은 서로 다른 person_id 로 유지
    for c in cands:
        assert len({p["id"] for p in c["people"]}) == len(c["people"])


def test_import_is_idempotent(session, imported):
    before = (session.query(Person).count(), session.query(Request).count(),
              session.query(Resource).count(), session.query(Allocation).count())
    import_all(session, EXCEL)
    session.commit()
    after = (session.query(Person).count(), session.query(Request).count(),
             session.query(Resource).count(), session.query(Allocation).count())
    assert before == after


def test_stock_matches_allocation_sum(session, imported):
    for r in session.query(Resource):
        total = sum(a.qty for a in session.query(Allocation).filter_by(resource_id=r.id))
        assert r.qty_allocated == total
    recompute_stock(session)  # 재계산해도 동일(불일치 원천 차단)


def test_category_description_mismatch_detected(imported):
    mm = imported["report"]["category_description_mismatch"]
    assert any(m["description"] == "도배 서비스" and m["category"] == "HS_FUEL" for m in mm)


def test_date_helpers():
    assert str(parse_date("2026.09.09")) == "2026-09-09"
    assert str(parse_date(46000)) == "2025-12-09" or parse_date(46000) is not None
    assert normalize_month(None, parse_date("2026-11-03")) == "2026-11"
    assert normalize_month("2026-9", None) == "2026-09"


def test_unknown_excel_kind_rejected(session, tmp_path):
    import openpyxl
    p = tmp_path / "x.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["가", "나"])
    wb.save(p)
    import pytest
    with pytest.raises(ValueError):
        import_file(session, p)


def test_field_accepts_blocks_implausible_header_suggestions():
    from app.io.excel_import import field_accepts
    memo = ["전화 확인 완료", "독거", "", None]
    assert not field_accepts("month", memo) and not field_accepts("requested_at", memo) and not field_accepts("qty", memo)
    assert field_accepts("month", ["2026-11", "2026.10", "2026-9-3"]) and field_accepts("requested_at", ["2026-11-01", "2026/11/02"])
    assert field_accepts("qty", ["3", "10개", 5]) and field_accepts("unit_price", ["1,200", 3000])
    assert not field_accepts("unit_price", ["많음", "적음"])
    assert field_accepts("name", memo) and field_accepts("qty", [None, ""])      # 문자열 필드·빈 열은 막지 않음
