"""스키마 v1 DB(자원 색상 컬럼 없음)가 시작할 때 자동으로 v2 로 올라가는지 확인한다."""
import json
import sqlite3

from sqlalchemy import text

from app.db.session import SCHEMA_VERSION, init_db, make_engine


def test_v1_database_gains_resource_color_column_and_keeps_rows(tmp_path):
    path = tmp_path / "old.db"
    e1 = make_engine(path)
    init_db(e1)                                    # 현재 스키마로 만든 뒤
    e1.dispose()
    con = sqlite3.connect(path)                    # color · birth_date · gender 컬럼을 떼어 내 v1 상태를 흉내 낸다
    con.executescript(
        "INSERT INTO person (name, protection_class, district, household_note, phone, history_only)"
        " VALUES ('홍길동','일반','가동','','',0);"
        "INSERT INTO resource (type, category, description, unit_price, qty_total, qty_allocated, month, ai_status, ai_category,"
        " ai_tags, ai_splittable, ai_model, ai_version, review_reason, reviewed, version)"
        " VALUES ('MF','MF_RICE','백미',0,5,0,'2026-11','none','','[]',1,'','','',0,1);"
        "ALTER TABLE resource DROP COLUMN color;"
        "ALTER TABLE person DROP COLUMN birth_date;"
        "ALTER TABLE person DROP COLUMN gender;"
        "DROP INDEX ix_person_rrn; ALTER TABLE person DROP COLUMN rrn;"
        "DROP INDEX ix_person_head_rrn; ALTER TABLE person DROP COLUMN head_rrn;"
        "ALTER TABLE person DROP COLUMN qualification;"
        "ALTER TABLE person DROP COLUMN household_size;"
        "ALTER TABLE person DROP COLUMN disability_grade;"
        "DROP INDEX ix_person_roster_status; ALTER TABLE person DROP COLUMN roster_status;"
        "ALTER TABLE person DROP COLUMN dropped_at; ALTER TABLE person DROP COLUMN dropped_reason;"
        "DROP INDEX ix_person_qualification_class; ALTER TABLE person DROP COLUMN qualification_class;"
        "ALTER TABLE person DROP COLUMN qualifications;"
        "UPDATE setting SET value='1' WHERE key='schema_version';")
    con.commit()
    con.close()

    e2 = make_engine(path)
    init_db(e2)                                    # 재시작 = 마이그레이션 실행
    with e2.connect() as c:
        assert c.execute(text("SELECT description, color FROM resource")).all() == [("백미", "")]
        assert c.execute(text("SELECT name, birth_date, gender FROM person")).all() == [("홍길동", None, "")]
        assert c.execute(text("SELECT rrn, head_rrn, qualification, household_size, disability_grade FROM person")).all() \
            == [("", "", "", None, "")]
        assert c.execute(text("SELECT roster_status, dropped_at, dropped_reason FROM person")).all() == [("", None, "")]
        idx = {r[1] for r in c.execute(text("PRAGMA index_list(person)"))}
        assert {"ix_person_rrn", "ix_person_head_rrn", "ix_person_rrn_hash", "ix_person_head_rrn_hash", "ix_person_roster_status"} <= idx
        assert c.execute(text("SELECT value FROM setting WHERE key='schema_version'")).scalar() in (SCHEMA_VERSION, str(SCHEMA_VERSION))
    init_db(e2)                                    # 두 번 실행해도 안전
    e2.dispose()


def test_v6_single_qualification_becomes_list(tmp_path):
    path = tmp_path / "v6.db"
    e1 = make_engine(path)
    init_db(e1)
    e1.dispose()
    con = sqlite3.connect(path)                    # 자격명이 문자열 하나뿐이던 v6 상태
    con.executescript(
        "INSERT INTO person (name, protection_class, district, household_note, phone, history_only, qualification)"
        " VALUES ('갑','일반','가동','','',0,'모자가족'), ('을','일반','가동','','',0,'기초의료급여'),"
        " ('병','일반','가동','','',0,''), ('정','일반','가동','','',0,'옛자격');"
        "DROP INDEX ix_person_qualification_class; ALTER TABLE person DROP COLUMN qualification_class;"
        "ALTER TABLE person DROP COLUMN qualifications;"
        "UPDATE setting SET value='6' WHERE key='schema_version';")
    con.commit()
    con.close()

    e2 = make_engine(path)
    init_db(e2)
    init_db(e2)                                    # 두 번 실행해도 같음
    with e2.connect() as c:
        rows = c.execute(text(
            "SELECT name, qualification, qualifications, qualification_class, protection_class FROM person ORDER BY id")).all()
    got = [(n, q, json.loads(qs), cls, prot) for n, q, qs, cls, prot in rows]
    assert got == [
        ("갑", "모자가족", ["모자가족"], "차상위", "차상위"),
        ("을", "기초의료급여", ["기초의료급여"], "수급자", "기초수급"),
        ("병", "", [], "", "일반"),
        ("정", "옛자격", ["옛자격"], "", "일반"),
    ]
    e2.dispose()


def test_v9_normalizes_medical_aid_values(tmp_path):
    path = tmp_path / "v9.db"
    e1 = make_engine(path)
    init_db(e1)
    e1.dispose()
    con = sqlite3.connect(path)
    con.executescript(
        "INSERT INTO person (name, protection_class, district, household_note, phone, history_only, medical_aid)"
        " VALUES ('갑','기초수급','가동','','',0,'의료급여1종'),"
        " ('을','기초수급','가동','','',0,'의료급여 2종'),"
        " ('병','일반','가동','','',0,'해당없음'),"
        " ('정','일반','가동','','',0,'특례');"
        "UPDATE setting SET value='9' WHERE key='schema_version';"
    )
    con.commit()
    con.close()

    e2 = make_engine(path)
    init_db(e2)
    init_db(e2)
    with e2.connect() as c:
        rows = c.execute(text("SELECT name, medical_aid FROM person ORDER BY id")).all()
        ver = c.execute(text("SELECT value FROM setting WHERE key='schema_version'")).scalar()
    assert rows == [("갑", "1종"), ("을", "2종"), ("병", ""), ("정", "특례")]
    assert ver in (SCHEMA_VERSION, str(SCHEMA_VERSION))
    e2.dispose()
