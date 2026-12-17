"""대상자 명부(가구원 단위) 엑셀 현행화: 추가·갱신·무시 열·오류 행·주민번호 마스킹."""
from __future__ import annotations

import json
from datetime import date
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.codes import (
    canonical_qualifications, classify_qualifications, mask_rrn, normalize_disability_grade, normalize_disability_type,
    normalize_medical_aid, normalize_rrn, qualification_class, split_qualifications,
)
from app.db.crypto import rrn_hash
from app.db.models import AuditLog, Person
from app.db.session import init_db, make_engine
from app.io.excel_import import detect_kind, import_file, preview_file
from app.main import create_app

HEADERS = ["관리행정동", "자격명", "가구원수", "가구주성명", "가구주주민번호", "가구주와의관계", "가구원성명",
           "가구원주민등록번호", "주소", "의료급여", "장애유형", "장애정도", "전화번호", "모바일번호", "보유자격"]
EXTRA = ["비고", "담당자"]          # 명부 항목이 아닌 열 → 무시

KIM = ["가동", "기초생계급여", 2, "김가장", "540315-1042817", "본인", "김가장", "540315-1042817", "서울시 가동 1-1",
       "1종", "지체", "심한", "02-111-1111", "010-1111-1111", "기초생계"]
KIM_WIFE = ["가동", "기초생계급여", 2, "김가장", "540315-1042817", "배우자", "이부인", "560101-2123456", "서울시 가동 1-1",
            "1종", "", "", "02-111-1111", "010-2222-2222", ""]
PARK = ["나동", "모자가족", 3, "박엄마", "850505-2345678", "본인", "박엄마", "850505-2345678", "서울시 나동 2-2",
        "", "", "", "", "010-3333-3333", "한부모"]


def xlsx(rows: list[list], headers: list[str] | None = None, *, title_rows: int = 0, extra: bool = True) -> bytes:
    """테스트용 명부 엑셀을 메모리에서 만든다(디스크에 저장하지 않음)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for i in range(title_rows):
        ws.append([f"대상자 명부 제목 {i + 1}"])
    hs = list(headers or HEADERS) + (EXTRA if extra else [])
    ws.append(hs)
    for r in rows:
        ws.append(list(r) + (["메모", "홍담당"] if extra else []))
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------- 코드값 정규화 ----------------
def test_code_helpers():
    assert normalize_rrn("540315-1042817") == "540315-1042817"
    assert normalize_rrn("5403151042817") == "540315-1042817"
    assert normalize_rrn(308214123456) == "030821-4123456"        # 엑셀 숫자로 앞자리 0이 사라진 값
    assert normalize_rrn("030821-4******") == "" and normalize_rrn("12345") == ""
    assert mask_rrn("540315-1042817") == "540315-1******"
    assert mask_rrn("") == ""
    assert qualification_class("기초생계급여") == "수급자" and qualification_class("차상위계층 확인") == "차상위"
    assert qualification_class("차상위계층확인") == "차상위" and qualification_class("모름") == ""
    assert normalize_disability_type("지체") == "지체장애" and normalize_disability_type("장루요루") == "장루·요루장애"
    assert normalize_disability_grade("심한") == "심한장애" and normalize_disability_grade("심하지않은장애") == "심하지 않은 장애"
    assert normalize_disability_grade("2급") == "심한장애" and normalize_disability_grade("5급") == "심하지 않은 장애"
    assert normalize_medical_aid("1종") == "1종" and normalize_medical_aid("의료급여1종") == "1종"
    assert normalize_medical_aid("의료급여 2종") == "2종" and normalize_medical_aid("기초의료급여2종") == "2종"
    assert normalize_medical_aid(1) == "1종" and normalize_medical_aid(2.0) == "2종"
    assert normalize_medical_aid("해당없음") == "" and normalize_medical_aid("특례") == "특례"


def test_detect_kind_roster_vs_others():
    assert detect_kind(HEADERS + EXTRA) == "roster"
    assert detect_kind(["가구원 성명", "가구원 주민등록번호", "주소"]) == "roster"      # 헤더 공백 차이 허용
    assert detect_kind(["성명", "요청유형", "세부요청내용"]) == "beneficiaries"
    assert detect_kind(["주소", "전화번호"]) is None


# ---------------- 자격명 여러 개 ----------------
def test_split_and_classify_qualifications():
    for cell in ("기초생계급여,모자가족", "기초생계급여 / 모자가족", "기초생계급여·모자가족", "기초생계급여\n모자가족",
                 "모자가족ㆍ기초생계급여; 모자가족"):
        assert canonical_qualifications(split_qualifications(cell)) == ["기초생계급여", "모자가족"], cell
    assert split_qualifications("차상위계층 확인") == ["차상위계층 확인"]        # 이름 안의 공백은 구분자가 아님
    assert split_qualifications("") == [] and split_qualifications(None) == []
    assert classify_qualifications(["모자가족", "기초생계급여"]) == "수급자"      # 둘 다면 높은 쪽
    assert classify_qualifications(["모자가족", "부자가족"]) == "차상위"
    assert classify_qualifications(["모름"]) == "" and classify_qualifications([]) == ""


def test_import_multi_value_cell(session):
    row = list(PARK)
    row[1] = "모자가족, 기초교육급여/없는자격"
    row[14] = "기초교육급여, 기초주거급여"                                  # 보유자격: 별도 필드로 보관
    out = import_file(session, xlsx([row]))
    session.commit()
    p = session.query(Person).one()
    assert p.qualifications == ["기초교육급여", "모자가족", "없는자격"]
    assert p.qualification == "기초교육급여, 모자가족, 없는자격"
    assert (p.qualification_class, p.protection_class) == ("수급자", "기초수급")
    assert p.held_qualifications == "기초교육급여, 기초주거급여"
    reasons = " ".join(w["reason"] for w in out["warnings"])
    assert "없는자격" in reasons and "보유자격" not in reasons


def test_held_qualifications_is_a_separate_field(session):
    row = list(PARK)
    row[1] = "모자가족"
    row[14] = "기초생계급여"                                              # 수급자 자격명이 있어도 분류에 쓰지 않음
    out = import_file(session, xlsx([row]))
    session.commit()
    p = session.query(Person).one()
    assert p.qualifications == ["모자가족"] and p.held_qualifications == "기초생계급여"
    assert (p.qualification_class, p.protection_class) == ("차상위", "차상위")
    assert out["warnings"] == []
    row[14] = "운전면허, 요양보호사"
    d = preview_file(xlsx([row]), s=session)["diff"]
    ch = {c["field"]: (c["before"], c["after"]) for c in d["changed_list"][0]["changes"]}
    assert ch == {"held_qualifications": ("기초생계급여", "운전면허, 요양보호사")}


def test_import_merges_rows_of_same_person(session):
    a, b = list(PARK), list(PARK)
    b[1] = "기초생계급여"
    b[13] = ""                                                        # 뒤 행의 빈 칸은 앞 행 값을 지우지 않음
    out = import_file(session, xlsx([a, b]))
    session.commit()
    assert (out["added"], out["duplicates_in_file"], out["skipped"]) == (1, 1, 0)
    p = session.query(Person).one()
    assert p.qualifications == ["기초생계급여", "모자가족"] and p.qualification_class == "수급자"
    assert p.mobile == "010-3333-3333"


def test_qualification_change_ignores_order(session):
    row = list(PARK)
    row[1] = "모자가족,기초생계급여"
    import_file(session, xlsx([row]))
    session.commit()
    row[1] = "기초생계급여 / 모자가족"
    assert preview_file(xlsx([row]), s=session)["diff"]["updated"] == 0
    row[1] = "모자가족"
    d = preview_file(xlsx([row]), s=session)["diff"]
    ch = {c["field"]: (c["before"], c["after"]) for c in d["changed_list"][0]["changes"]}
    assert ch["qualifications"] == ("기초생계급여, 모자가족", "모자가족")
    assert ch["qualification_class"] == ("수급자", "차상위")
    assert ch["protection_class"] == ("기초수급", "차상위")


# ---------------- 가져오기 본체 ----------------
def test_roster_import_adds_people_and_ignores_extra_columns(session):
    out = import_file(session, xlsx([KIM, KIM_WIFE, PARK]))
    session.commit()
    assert out["kind"] == "roster"
    assert (out["added"], out["updated"], out["unchanged"], out["skipped"]) == (3, 0, 0, 0)
    assert out["ignored_headers"] == EXTRA and out["unmapped_headers"] == []

    kim = session.query(Person).filter_by(rrn_hash=rrn_hash("540315-1042817")).one()
    assert (kim.name, kim.district, kim.qualification, kim.household_size) == ("김가장", "가동", "기초생계급여", 2)
    assert (kim.head_name, kim.head_rrn, kim.relation_to_head) == ("김가장", "540315-1042817", "본인")
    assert (kim.address, kim.medical_aid, kim.phone, kim.mobile) == ("서울시 가동 1-1", "1종", "02-111-1111", "010-1111-1111")
    assert (kim.disability_type, kim.disability_grade, kim.held_qualifications) == ("지체장애", "심한장애", "기초생계")
    assert kim.protection_class == "기초수급"                         # 자격분류 수급자 → 보호구분
    assert (kim.birth_date, kim.gender) == (date(1954, 3, 15), "남")  # 주민번호에서 생년월일·성별
    park = session.query(Person).filter_by(name="박엄마").one()
    assert park.protection_class == "차상위" and park.gender == "여"
    wife = session.query(Person).filter_by(name="이부인").one()
    assert wife.head_rrn == kim.rrn and wife.relation_to_head == "배우자"   # 같은 가구
    for p in session.query(Person):                                    # 무시한 열의 값은 어디에도 저장되지 않음
        assert "홍담당" not in (p.household_note, p.held_qualifications, p.address)


def test_roster_reimport_updates_existing_and_adds_new(session):
    import_file(session, xlsx([KIM, KIM_WIFE]))
    session.commit()
    kim_id = session.query(Person).filter_by(rrn_hash=rrn_hash("540315-1042817")).one().id

    kim2 = list(KIM)
    kim2[2] = 1                       # 가구원수 변경
    kim2[13] = "010-9999-9999"        # 모바일번호 변경
    kim2[10], kim2[11] = "", ""      # 장애 정보 해제(빈 칸 = 현행 명부 기준으로 비움)
    out = import_file(session, xlsx([kim2, KIM_WIFE, PARK]))
    session.commit()
    assert (out["added"], out["updated"], out["unchanged"], out["skipped"]) == (1, 1, 1, 0)
    assert session.query(Person).count() == 3
    kim = session.get(Person, kim_id)
    assert (kim.household_size, kim.mobile, kim.disability_type, kim.disability_grade) == (1, "010-9999-9999", "", "")

    again = import_file(session, xlsx([kim2, KIM_WIFE, PARK]))       # 같은 파일 재실행 = 변경 없음(멱등)
    assert (again["added"], again["updated"], again["unchanged"]) == (0, 0, 3)


def test_roster_error_rows_are_reported_and_skipped(session):
    no_rrn = list(PARK)
    no_rrn[7] = ""
    masked = list(PARK)
    masked[6], masked[7] = "최가림", "850505-2******"
    no_name = list(KIM_WIFE)
    no_name[6] = ""
    odd = list(KIM)
    odd[1], odd[10] = "없는자격", "외계장애"
    out = import_file(session, xlsx([no_rrn, masked, no_name, odd]))
    assert (out["added"], out["skipped"]) == (1, 3)
    assert [e["row"] for e in out["errors"]] == [2, 3, 4]             # 엑셀 행 번호(헤더 1행)
    assert all("850505" not in e["reason"] for e in out["errors"])    # 오류 사유에 주민번호를 싣지 않음
    reasons = " ".join(w["reason"] for w in out["warnings"])
    assert "없는자격" in reasons and "외계장애" in reasons             # 목록 밖 값은 저장하되 경고


def test_roster_header_detection_with_title_rows_and_numeric_rrn(session):
    child = ["다동", "기초교육급여", 2, "정아빠", "800101-1111111", "자녀", "정아이", 308214123456, "", "", "", "", "", "", ""]
    out = import_file(session, xlsx([child], title_rows=2))
    assert out["added"] == 1 and out["errors"] == []
    p = session.query(Person).filter_by(name="정아이").one()
    assert p.rrn == "030821-4123456" and p.birth_date == date(2003, 8, 21) and p.gender == "여"


def test_roster_links_existing_person_without_rrn(session):
    legacy = Person(name="김가장", district="가동", protection_class="일반", birth_date=date(1954, 3, 15), birth_year=1954)
    session.add(legacy)
    session.commit()
    out = import_file(session, xlsx([KIM]))
    session.commit()
    assert (out["added"], out["updated"], out["linked_existing"]) == (0, 1, 1)
    assert session.query(Person).count() == 1
    assert session.get(Person, legacy.id).rrn == "540315-1042817"


def test_roster_only_known_columns_needed(session):
    """명부 열 일부만 있는 파일도 받아들이고, 없는 열은 기존 값을 건드리지 않는다."""
    import_file(session, xlsx([KIM]))
    session.commit()
    out = import_file(session, xlsx([["010-5555-5555", "김가장", "540315-1042817"]],
                                    headers=["모바일번호", "가구원성명", "가구원주민등록번호"], extra=False))
    session.commit()
    assert out["updated"] == 1
    kim = session.query(Person).one()
    assert kim.mobile == "010-5555-5555" and kim.address == "서울시 가동 1-1" and kim.qualification == "기초생계급여"


def test_preview_roster_does_not_ask_mapping_for_extra_columns():
    pv = preview_file(xlsx([KIM]))
    assert pv["kind"] == "roster" and pv["unmapped_headers"] == [] and pv["ignored_headers"] == EXTRA
    assert "__row__" not in pv["sample"][0]


# ---------------- API ----------------
@pytest.fixture()
def client():
    e = make_engine(":memory:")
    init_db(e)
    sf = sessionmaker(bind=e, expire_on_commit=False)
    app = create_app(session_factory=sf, start_ai=False, require_auth=False)
    with TestClient(app) as c:
        c.sf = sf
        yield c
    e.dispose()


def post_xlsx(c, url, data):
    return c.post(url, files={"file": ("명부.xlsx", data, "application/octet-stream")})


def test_api_upload_preview_and_masking(client):
    assert client.put("/api/settings", json={"mask_rrn": True}).status_code == 200
    pv = post_xlsx(client, "/api/io/preview", xlsx([KIM, KIM_WIFE]))
    assert pv.status_code == 200, pv.text
    assert pv.json()["kind"] == "roster" and pv.json()["unmapped_headers"] == []
    assert "1042817" not in pv.text and "2123456" not in pv.text     # 미리보기 응답(샘플 행 포함)에도 원문 없음

    r = post_xlsx(client, "/api/io/import", xlsx([KIM, KIM_WIFE]))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["kind"] == "roster" and j["added"] == 2 and j["ignored_headers"] == EXTRA

    lst = client.get("/api/persons?sort=name")
    body = lst.text
    assert "1042817" not in body and "2123456" not in body           # 원문 주민번호는 응답에 없음
    items = {p["name"]: p for p in lst.json()["items"]}
    kim = items["김가장"]
    assert kim["rrn_display"] == "540315-1******" and kim["head_rrn_display"] == "540315-1******"
    assert kim["qualification"] == "기초생계급여" and kim["qualification_class"] == "수급자"
    assert kim["disability_type"] == "지체장애" and kim["mobile"] == "010-1111-1111"
    assert "rrn" not in kim and "head_rrn" not in kim

    s = client.get(f"/api/persons/{kim['id']}/summary").json()
    assert [m["name"] for m in s["household"]] == ["김가장", "이부인"]
    assert "1042817" not in json.dumps(s, ensure_ascii=False)

    assert client.get("/api/persons?q=540315").json()["total"] == 1     # 생년월일 6자리(주민번호 앞자리) 검색
    assert client.get("/api/persons?q=1042817").json()["total"] == 0    # 뒷자리로는 찾을 수 없음
    with client.sf() as db:                                              # 감사 로그에도 원문 주민번호 없음
        logs = json.dumps([[a.before, a.after] for a in db.query(AuditLog)], ensure_ascii=False)
        assert "1042817" not in logs


def test_api_masks_rrn_by_default_and_allows_toggle(client):
    assert client.get("/api/settings").json()["mask_rrn"] is True       # 기본은 뒷자리 마스킹(개인정보 보호)
    pv = post_xlsx(client, "/api/io/preview", xlsx([KIM])).json()
    assert pv["diff"]["added_list"][0]["rrn_display"] == "540315-1******"
    assert post_xlsx(client, "/api/io/import", xlsx([KIM])).status_code == 200

    kim = client.get("/api/persons").json()["items"][0]
    assert kim["rrn_display"] == "540315-1******" and kim["head_rrn_display"] == "540315-1******"
    assert client.get(f"/api/persons/{kim['id']}/summary").json()["person"]["rrn_display"] == "540315-1******"

    assert client.put("/api/settings", json={"mask_rrn": "false"}).status_code == 422
    assert client.put("/api/settings", json={"mask_rrn": False}).json()["mask_rrn"] is False
    assert client.get("/api/persons").json()["items"][0]["rrn_display"] == "540315-1042817"
    assert client.put("/api/settings", json={"mask_rrn": True}).json()["mask_rrn"] is True
    assert client.get("/api/persons").json()["items"][0]["rrn_display"] == "540315-1******"
    with client.sf() as db:                                              # 감사 로그는 설정과 무관하게 가림
        logs = json.dumps([[a.before, a.after] for a in db.query(AuditLog)], ensure_ascii=False)
        assert "1042817" not in logs


def test_api_create_update_validates_codes_and_rrn(client):
    client.put("/api/settings", json={"mask_rrn": True})
    r = client.post("/api/persons", json={
        "name": "한새롬", "rrn": "9001012345678", "qualifications": ["차상위장애인"], "protection_class": "일반",
        "disability_type": "시각장애", "disability_grade": "심하지 않은 장애", "household_size": 1,
    })
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["rrn_display"] == "900101-2******" and p["birth_date"] == "1990-01-01" and p["gender"] == "여"

    assert client.post("/api/persons", json={"name": "중복", "rrn": "900101-2345678"}).status_code == 409
    assert client.post("/api/persons", json={"name": "형식", "rrn": "900101"}).status_code == 422
    assert p["qualification_class"] == "차상위" and p["protection_class"] == "차상위"   # 분류·보호구분 자동
    assert client.patch(f"/api/persons/{p['id']}", json={"qualifications": ["없는자격"]}).status_code == 422
    both = client.patch(f"/api/persons/{p['id']}", json={"qualifications": ["모자가족", "기초의료급여"]}).json()
    assert both["qualifications"] == ["기초의료급여", "모자가족"]                      # 코드표 순서
    assert (both["qualification_class"], both["protection_class"]) == ("수급자", "기초수급")
    keep = client.patch(f"/api/persons/{p['id']}", json={"protection_class": "일반"}).json()
    assert keep["protection_class"] == "기초수급"                                      # 자격분류를 따름
    assert client.get("/api/persons?qualification_class=수급자").json()["total"] == 1
    assert client.get("/api/persons?qualification_class=차상위").json()["total"] == 0
    none = client.patch(f"/api/persons/{p['id']}", json={"qualifications": []}).json()
    assert (none["qualifications"], none["qualification_class"]) == ([], "")
    assert client.patch(f"/api/persons/{p['id']}", json={"disability_grade": "중간"}).status_code == 422

    u = client.patch(f"/api/persons/{p['id']}", json={"disability_type": "청각", "medical_aid": "의료급여2종", "mobile": "010-0000-0000", "address": "나동"})
    assert u.status_code == 200, u.text
    assert u.json()["disability_type"] == "청각장애" and u.json()["medical_aid"] == "2종" and u.json()["mobile"] == "010-0000-0000"
    assert client.patch(f"/api/persons/{p['id']}", json={"medical_aid": "3종"}).status_code == 422
    codes = client.get("/api/codes").json()
    assert codes["qualifications"]["수급자"][0] == "기초생계급여" and len(codes["disability_types"]) == 15
    assert codes["disability_grades"] == ["심한장애", "심하지 않은 장애"]
    assert codes["medical_aid_types"] == ["1종", "2종"]
    with client.sf() as db:
        logs = json.dumps([[a.before, a.after] for a in db.query(AuditLog)], ensure_ascii=False)
        assert "2345678" not in logs and "010-0000-0000" not in logs


def test_roster_import_normalizes_medical_aid_variants(session):
    r1 = list(KIM)
    r1[9] = "의료급여1종"
    r2 = list(KIM_WIFE)
    r2[9] = "의료급여 2종"
    r3 = list(PARK)
    r3[9] = "해당없음"
    import_file(session, xlsx([r1, r2, r3]))
    session.commit()
    got = {p.name: p.medical_aid for p in session.query(Person)}
    assert got == {"김가장": "1종", "이부인": "2종", "박엄마": ""}


def test_api_rrn_only_registration_links_with_excel_and_updates_birth_gender(client):
    # 대상자 추가(성명 + 주민번호 + 본인): 생년월일/성별/가구주 주민번호가 자동 산출된다
    r = client.post("/api/persons", json={
        "name": "김가장", "rrn": "540315-1042817",
        "head_name": "김가장", "relation_to_head": "본인",
        "district": "가동", "protection_class": "일반",
    })
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["birth_date"] == "1954-03-15"
    assert created["birth_year"] == 1954
    assert created["gender"] == "남"
    assert created["head_rrn_display"] == "540315-1******"

    # 이후 동일 주민번호 엑셀 명부 업로드 시 중복 생성 없이 기존 대상자에 1:1 병합된다
    imp = post_xlsx(client, "/api/io/import", xlsx([KIM]))
    assert imp.status_code == 200, imp.text
    ij = imp.json()
    assert ij["added"] == 0 and ij["updated"] == 1

    # 주민번호만 수정하고 birth_date를 보내지 않으며 기존 gender('남')를 그대로 보내도 새 주민번호 기준으로 갱신된다
    upd = client.patch(f"/api/persons/{created['id']}", json={
        "name": "김가장", "gender": "남", "rrn": "020405-4123456",
    })
    assert upd.status_code == 200, upd.text
    uj = upd.json()
    assert uj["birth_date"] == "2002-04-05"
    assert uj["birth_year"] == 2002
    assert uj["gender"] == "여"
    assert uj["rrn_display"] == "020405-4******"
