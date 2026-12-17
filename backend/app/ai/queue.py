"""LLM 호출 직렬화 작업 큐 + SSE 이벤트 브로커.
우선순위: 0=사용자 대기(설명·명령) > 1=신규 등록 분석 > 2=일괄 재분석. 동시 실행은 1개(OLLAMA_NUM_PARALLEL=1 정책)."""
from __future__ import annotations

import asyncio
import itertools
import json
import threading
import weakref
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Request, Resource
from . import enrich
from .ollama_client import OllamaClient, active_client

PRIO_USER, PRIO_NEW, PRIO_BULK = 0, 1, 2
_ollama_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()


def ollama_slot() -> asyncio.Lock:
    """현재 이벤트 루프에서 Ollama 호출(백그라운드 큐 + 대화형 API)을 1건씩 직렬화하는 락."""
    loop = asyncio.get_running_loop()
    lock = _ollama_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _ollama_locks[loop] = lock
    return lock


class EventBroker:
    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, event: dict[str, Any]) -> None:
        """어느 스레드에서든 호출 가능(동기 엔드포인트는 스레드풀에서 실행됨)."""
        def _put() -> None:
            for q in list(self._subs):
                try:
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    pass
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(_put)


broker = EventBroker()


class AiQueue:
    def __init__(self, session_factory: Callable[[], Session], client_provider: Callable[[], OllamaClient | None] | None = None):
        self.session_factory = session_factory
        self.client_provider = client_provider or active_client
        self._q: asyncio.PriorityQueue | None = None
        self._task: asyncio.Task | None = None
        self._seq = itertools.count()
        self.total = self.done = self.failed = 0
        self.running: str | None = None
        self._pending: set[tuple] = set()
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    # ---- 수명주기 ----
    async def start(self) -> None:
        self._q = asyncio.PriorityQueue()
        self._loop = asyncio.get_running_loop()
        broker.bind(self._loop)
        self._task = asyncio.create_task(self._worker(), name="ai-queue")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    # ---- 등록 ----
    def enqueue(self, kind: str, payload: dict, priority: int = PRIO_NEW) -> bool:
        """kind: request|resource|explain. 같은 작업이 이미 대기 중이면 무시."""
        if self._q is None or self._loop is None:
            return False
        key = (kind, json.dumps(payload, sort_keys=True))
        with self._lock:                    # 동기 엔드포인트(스레드풀)에서도 호출되므로 보호
            if key in self._pending:
                return False
            self._pending.add(key)
            self.total += 1
            item = (priority, next(self._seq), kind, payload, key)
        # asyncio.PriorityQueue 는 스레드 안전하지 않으므로 루프 스레드에서 넣는다
        self._loop.call_soon_threadsafe(self._q.put_nowait, item)
        self._emit()
        return True

    def enqueue_pending(self, bulk: bool = False) -> int:
        """ai_status 가 none(미분석)인 요청/자원을 모두 큐에 올린다."""
        n = 0
        prio = PRIO_BULK if bulk else PRIO_NEW
        with self.session_factory() as s:
            for rid in s.scalars(select(Request.id).where(Request.ai_status == "none", Request.status.in_(("open", "matched")))):
                n += self.enqueue("request", {"id": rid}, prio)
            for rid in s.scalars(select(Resource.id).where(Resource.ai_status == "none")):
                n += self.enqueue("resource", {"id": rid}, prio)
        return n

    def stats(self) -> dict:
        waiting = self._q.qsize() if self._q else 0
        return {"total": self.total, "done": self.done, "failed": self.failed, "waiting": waiting,
                "running": self.running, "active": self._q is not None}

    def _emit(self) -> None:
        broker.publish({"type": "ai_progress", **self.stats()})

    # ---- 작업자 ----
    async def _worker(self) -> None:
        assert self._q is not None
        while True:
            prio, _seq, kind, payload, key = await self._q.get()
            self.running = f"{kind}:{payload.get('id', '')}"
            self._emit()
            try:
                await self._run(kind, payload)
                self.done += 1
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - 작업 하나의 실패가 큐를 멈추지 않게
                self.failed += 1
            finally:
                with self._lock:
                    self._pending.discard(key)
                self.running = None
                self._emit()

    async def _run(self, kind: str, payload: dict) -> None:
        client = self.client_provider()
        async with ollama_slot():
            with self.session_factory() as s:
                if kind == "request":
                    await enrich.enrich_request(s, payload["id"], client)
                    s.commit()
                    broker.publish({"type": "review_changed"})
                elif kind == "resource":
                    await enrich.enrich_resource(s, payload["id"], client)
                    s.commit()
                    broker.publish({"type": "review_changed"})
                elif kind == "explain":
                    from . import assist
                    await assist.explain_llm(s, payload["request_id"], payload["resource_id"], client)
                    s.commit()
                    broker.publish({"type": "explanation", **payload})
