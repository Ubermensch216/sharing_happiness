"""Ollama 클라이언트: 헬스체크, JSON Schema 구조화 출력, 도구 호출, 임베딩. 모든 호출은 로컬(127.0.0.1)."""
from __future__ import annotations

import base64
import json
import time
from typing import Any

import httpx

from .. import config


class OllamaUnavailable(Exception):
    """Ollama 미실행/연결 불가/타임아웃 — 호출자는 규칙 기반 폴백으로 처리한다."""


class OllamaError(Exception):
    """응답은 왔으나 형식이 잘못됨(JSON 파싱 실패 등)."""


class OllamaClient:
    def __init__(self, base_url: str | None = None, llm_model: str | None = None, embed_model: str | None = None):
        self.base_url = (base_url or config.OLLAMA_URL).rstrip("/")
        self.llm_model = llm_model or config.LLM_MODEL
        self.embed_model = embed_model or config.EMBED_MODEL
        self._health: tuple[float, dict] | None = None

    async def _post(self, path: str, payload: dict, timeout: float, retries: int = 1) -> dict:
        last: Exception | None = None
        for attempt in range(retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout) as c:
                    r = await c.post(self.base_url + path, json=payload)
                if r.status_code >= 500:
                    raise OllamaUnavailable(f"Ollama {r.status_code}: {r.text[:200]}")
                if r.status_code >= 400:
                    raise OllamaError(f"Ollama {r.status_code}: {r.text[:200]}")
                return r.json()
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.ConnectTimeout, httpx.RemoteProtocolError, httpx.PoolTimeout) as e:
                last = e
            except OllamaUnavailable as e:
                last = e
        raise OllamaUnavailable(f"Ollama 호출 실패: {last!r}")

    async def health(self, force: bool = False) -> dict:
        now = time.monotonic()
        if not force and self._health and now - self._health[0] < 10:
            return self._health[1]
        info: dict[str, Any] = {"ok": False, "llm_ready": False, "embed_ready": False, "models": [],
                                "llm_model": self.llm_model, "embed_model": self.embed_model}
        try:
            async with httpx.AsyncClient(timeout=2.0) as c:
                r = await c.get(self.base_url + "/api/tags")
            names = [m.get("name", "") for m in r.json().get("models", [])]
            info["models"] = names
            info["llm_ready"] = self._has(names, self.llm_model)
            info["embed_ready"] = self._has(names, self.embed_model)
            info["ok"] = True
        except Exception as e:  # noqa: BLE001
            info["error"] = str(e)[:200]
        self._health = (now, info)
        return info

    @staticmethod
    def _has(names: list[str], model: str) -> bool:
        base = model.split(":")[0]
        return any(n == model or n.split(":")[0] == base and ":" not in model for n in names)

    # ---------- 채팅 ----------
    async def chat(self, messages: list[dict], schema: dict | None = None, tools: list[dict] | None = None,
                   timeout: float | None = None, temperature: float = 0.0, think: bool = False) -> dict:
        payload: dict[str, Any] = {
            "model": self.llm_model, "messages": messages, "stream": False, "think": think,
            "keep_alive": "30m", "options": {"temperature": temperature},
        }
        if schema is not None:
            payload["format"] = schema
        if tools:
            payload["tools"] = tools
        data = await self._post("/api/chat", payload, timeout or config.LLM_TIMEOUT)
        return data.get("message", {})

    async def chat_json(self, messages: list[dict], schema: dict, timeout: float | None = None,
                        images: list[bytes] | None = None) -> dict:
        if images:
            messages = [dict(m) for m in messages]
            messages[-1]["images"] = [base64.b64encode(b).decode() for b in images]
        msg = await self.chat(messages, schema=schema, timeout=timeout)
        try:
            return json.loads(msg.get("content", ""))
        except json.JSONDecodeError as e:
            raise OllamaError(f"JSON 파싱 실패: {msg.get('content', '')[:120]!r}") from e

    async def chat_text(self, messages: list[dict], timeout: float | None = None) -> str:
        msg = await self.chat(messages, timeout=timeout)
        return (msg.get("content") or "").strip()

    async def chat_tools(self, messages: list[dict], tools: list[dict], timeout: float | None = None) -> list[dict]:
        msg = await self.chat(messages, tools=tools, timeout=timeout)
        return [tc.get("function", {}) for tc in msg.get("tool_calls", []) or []]

    # ---------- 임베딩 ----------
    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        data = await self._post("/api/embed", {"model": self.embed_model, "input": texts, "keep_alive": "30m"},
                                config.EMBED_TIMEOUT)
        embs = data.get("embeddings")
        if not embs or len(embs) != len(texts):
            raise OllamaError("임베딩 응답 형식 오류")
        return embs


_client: OllamaClient | None = None


def get_client() -> OllamaClient:
    global _client
    if _client is None:
        _client = OllamaClient()
    return _client


def set_client(c: OllamaClient | None) -> None:
    """테스트에서 모의 클라이언트를 주입."""
    global _client
    _client = c
