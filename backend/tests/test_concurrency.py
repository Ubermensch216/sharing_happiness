"""회귀: AI 분석이 LLM 응답을 기다리는 동안 DB 쓰기 잠금을 잡으면, 사용자의 드롭/확정이
'database is locked' 로 실패한다(실제 서버에서 발견된 버그). 파일 DB(WAL)로 검증한다."""
import asyncio
import time

import pytest
from sqlalchemy.orm import sessionmaker

import app.config as cfg
from app.ai import assist, enrich
from app.db.models import Person, Request
from app.db.session import init_db, make_engine
from tests import factories as f
from tests.test_ai import FakeClient


class SlowClient(FakeClient):
    def __init__(self, delay=1.0):
        super().__init__()
        self.delay = delay

    async def chat_json(self, messages, schema, timeout=None, images=None):
        await asyncio.sleep(self.delay)
        return await super().chat_json(messages, schema, timeout, images)

    async def chat_text(self, messages, timeout=None):
        await asyncio.sleep(self.delay)
        return await super().chat_text(messages, timeout)


@pytest.fixture()
def file_db(tmp_path):
    e = make_engine(tmp_path / "t.db")
    init_db(e)
    yield sessionmaker(bind=e, expire_on_commit=False)
    e.dispose()


def user_write(sf) -> float:
    """다른 사용자(스레드)의 쓰기 — 드래그 드롭이 만드는 INSERT 와 같은 종류."""
    with sf() as s2:
        t = time.perf_counter()
        s2.add(Person(name="동시사용자", protection_class="일반"))
        s2.commit()
        return time.perf_counter() - t


@pytest.mark.parametrize("kind", ["request", "resource", "explain"])
async def test_user_write_not_blocked_while_llm_in_flight(file_db, monkeypatch, kind):
    monkeypatch.setattr(cfg, "AI_ENABLED", True)
    with file_db() as s:
        p = f.person(s, prot="기초수급")
        r = f.request(s, p, "MF", detail="쌀이 필요해요")
        res = f.resource(s, "MF", "MF_RICE", desc="백미")
        s.commit()
        rid, resid = r.id, res.id

    worker = file_db()
    client = SlowClient(1.0)
    if kind == "request":
        task = asyncio.create_task(enrich.enrich_request(worker, rid, client))
    elif kind == "resource":
        task = asyncio.create_task(enrich.enrich_resource(worker, resid, client))
    else:
        task = asyncio.create_task(assist.explain_llm(worker, rid, resid, client))
    await asyncio.sleep(0.35)                      # LLM 호출이 진행 중인 시점
    assert not task.done()

    elapsed = await asyncio.to_thread(user_write, file_db)
    assert elapsed < 0.3, f"LLM 대기 중 사용자 쓰기가 {elapsed:.2f}s 막힘 (DB 잠금을 잡고 있음)"

    out = await task                               # 사용자 쓰기가 끼어든 뒤에도 AI 결과 저장은 성공해야 함(스냅샷 충돌 없음)
    worker.commit()
    worker.close()
    with file_db() as s:
        assert s.query(Person).filter_by(name="동시사용자").count() == 1
        if kind == "request":
            assert out["status"] == "done" and s.get(Request, rid).ai_status == "done"
        elif kind == "explain":
            assert out and s.get(__import__("app.db.models", fromlist=["ExplanationCache"]).ExplanationCache,
                                 assist.cache_key(rid, resid)) is not None


async def test_many_concurrent_user_writes_during_queue_processing(file_db, monkeypatch):
    """큐가 여러 건을 처리하는 동안 사용자가 계속 쓰기를 해도 모두 성공해야 한다."""
    from app.ai.queue import AiQueue
    monkeypatch.setattr(cfg, "AI_ENABLED", True)
    with file_db() as s:
        p = f.person(s)
        ids = [f.request(s, p, "MF", detail=f"쌀 {i}").id for i in range(4)]
        s.commit()
    q = AiQueue(file_db, lambda: SlowClient(0.4))
    await q.start()
    for i in ids:
        q.enqueue("request", {"id": i})
    worst = 0.0
    for _ in range(8):
        worst = max(worst, await asyncio.to_thread(user_write, file_db))
        await asyncio.sleep(0.15)
    for _ in range(200):
        if q.done + q.failed >= 4:
            break
        await asyncio.sleep(0.05)
    await q.stop()
    assert q.failed == 0 and q.done == 4
    assert worst < 0.3, f"최대 쓰기 지연 {worst:.2f}s"
    with file_db() as s:
        assert s.query(Person).filter_by(name="동시사용자").count() == 8
        assert all(r.ai_status == "done" for r in s.query(Request))
