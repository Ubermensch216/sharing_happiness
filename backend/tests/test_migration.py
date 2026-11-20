"""스키마 v1 DB(자원 색상 컬럼 없음)가 시작할 때 자동으로 v2 로 올라가는지 확인한다."""
import sqlite3

from sqlalchemy import text

from app.db.session import init_db, make_engine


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
        "UPDATE setting SET value='1' WHERE key='schema_version';")
    con.commit()
    con.close()

    e2 = make_engine(path)
    init_db(e2)                                    # 재시작 = 마이그레이션 실행
    with e2.connect() as c:
        assert c.execute(text("SELECT description, color FROM resource")).all() == [("백미", "")]
        assert c.execute(text("SELECT name, birth_date, gender FROM person")).all() == [("홍길동", None, "")]
        assert c.execute(text("SELECT value FROM setting WHERE key='schema_version'")).scalar() in (4, "4")
    init_db(e2)                                    # 두 번 실행해도 안전
    e2.dispose()
