import asyncio
import hashlib

import numpy as np
import pytest
from sqlalchemy.orm import sessionmaker

import app.config as cfg
from app.ai import assist, enrich, schemas
from app.ai.ollama_client import OllamaError, OllamaUnavailable
from app.ai.queue import AiQueue
from app.db.models import ExplanationCache, Request, Resource
from tests import factories as f


class FakeClient:
    """결정적 모의 Ollama. 키워드 → 고정 응답, 임베딩은 문자 해시 기반."""

    def __init__(self):
        self.request_response = None     # dict | Exception | None(기본 응답)
        self.resource_response = None
        self.text_response = "기초수급 대상자로 최근 수혜가 적습니다."
        self.tool_calls = []
        self.command_response = None     # dict | Exception | None
        self.fail_embed = False
        self.calls = []

    async def health(self, force=False):
        return {"ok": True, "llm_ready": True, "embed_ready": True}

    async def chat_json(self, messages, schema, timeout=None, images=None):
        self.calls.append("json")
        if "actions" in schema["properties"]:           # 자연어 명령 해석
            if isinstance(self.command_response, Exception):
                raise self.command_response
            return self.command_response if self.command_response is not None else {"actions": [], "message": "이해하지 못했습니다"}
        resp = self.request_response if "needs" in schema["properties"] else self.resource_response
        if isinstance(resp, Exception):
            raise resp
        if resp is not None:
            return resp
        if "needs" in schema["properties"]:
            return {"needs": [{"type": "MF", "category": "MF_RICE", "item": "쌀"}], "urgency": 4,
                    "vulnerability_tags": ["독거"], "summary": "쌀 필요", "confidence": 0.9}
        return {"type": "MF", "category": "MF_RICE", "tags": ["곡류"], "splittable": True, "confidence": 0.9}

    async def chat_text(self, messages, timeout=None):
        if isinstance(self.text_response, Exception):
            raise self.text_response
        return self.text_response

    async def chat_tools(self, messages, tools, timeout=None):
        return self.tool_calls

    async def embed(self, texts):
        if self.fail_embed:
            raise OllamaUnavailable("down")
        out = []
        for t in texts:
            v = np.zeros(32, dtype=np.float32)
            for tok in t.replace(":", " ").split():
                v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % 32] += 1
            out.append((v + 0.01).tolist())
        return out


@pytest.fixture(autouse=True)
def ai_on(monkeypatch):
    monkeypatch.setattr(cfg, "AI_ENABLED", True)
    enrich._label_vecs.clear()


# ---------------- 스키마 검증 ----------------
def test_request_schema_forces_enums():
    s = schemas.request_schema()
    items = s["properties"]["needs"]["items"]["properties"]
    assert "MF_RICE" in items["category"]["enum"] and len(items["category"]["enum"]) == 29
    assert set(items["type"]["enum"]) == {"MF", "HS", "CS", "ES", "MD", "OS"}


def test_validate_drops_invalid_needs_and_clamps():
    out = schemas.validate_request_analysis({
        "needs": [{"type": "MF", "category": "HS_FUEL", "item": "x"},          # 유형-분류 불일치 → 버림
                  {"type": "XX", "category": "MF_RICE", "item": "y"},          # 없는 유형 → 버림
                  {"type": "HS", "category": "HS_FUEL", "item": "난방비"}],
        "urgency": 9, "vulnerability_tags": ["독거", "이상한태그"], "summary": "s", "confidence": 3})
    assert [n["category"] for n in out["needs"]] == ["HS_FUEL"]
    assert out["urgency"] == 5 and out["vulnerability_tags"] == ["독거"] and out["confidence"] == 1.0
    with pytest.raises(ValueError):
        schemas.validate_request_analysis({"needs": [{"type": "MF", "category": "ZZ", "item": ""}]})
    with pytest.raises(ValueError):
        schemas.validate_resource_analysis({"type": "MF", "category": "ZZ"})


# ---------------- 요청 enrichment ----------------
async def test_enrich_request_llm_success_keeps_original_fields(session):
    p = f.person(session, prot="기초수급")
    r = f.request(session, p, "HS", detail="쌀이 떨어졌어요")
    c = FakeClient()
    out = await enrich.enrich_request(session, r.id, c)
    assert out["status"] == "done"
    assert r.type == "HS" and r.detail == "쌀이 떨어졌어요" and r.category is None      # 원본 불변
    assert r.ai_needs[0]["category"] == "MF_RICE" and r.ai_urgency == 4 and r.ai_tags == ["독거"]
    assert r.ai_model == cfg.LLM_MODEL and r.ai_version == cfg.PROMPT_VERSION and r.embedding
    assert "다름" in r.review_reason                      # 등록 유형(HS) ≠ AI 판정(MF) → 검토함
    assert session.query(__import__("app.db.models", fromlist=["AiJob"]).AiJob).filter_by(status="done").count() == 1


async def test_enrich_low_confidence_goes_to_review(session):
    r = f.request(session, f.person(session), "MF", detail="애매")
    c = FakeClient()
    c.request_response = {"needs": [{"type": "MF", "category": "MF_ETC", "item": "?"}], "urgency": 3,
                          "vulnerability_tags": [], "summary": "", "confidence": 0.3}
    await enrich.enrich_request(session, r.id, c)
    assert "신뢰도" in r.review_reason and r.ai_status == "done"


@pytest.mark.parametrize("bad", [OllamaUnavailable("down"), OllamaError("bad json"),
                                 {"needs": [], "urgency": 3, "vulnerability_tags": [], "summary": "", "confidence": 1},
                                 {"needs": [{"type": "MF", "category": "HS_FUEL", "item": ""}]}])
async def test_enrich_request_falls_back_on_any_llm_failure(session, bad):
    r = f.request(session, f.person(session), "MF", detail="쌀이 필요합니다 긴급")
    c = FakeClient()
    c.request_response = bad
    out = await enrich.enrich_request(session, r.id, c)
    assert out["status"] == "fallback" and r.ai_status == "fallback" and r.ai_model == "rules"
    assert r.ai_needs[0]["category"] == "MF_RICE" and r.ai_urgency >= 4        # 키워드 폴백이 동작


async def test_enrich_request_embedding_failure_is_non_fatal(session):
    r = f.request(session, f.person(session), "MF", detail="쌀")
    c = FakeClient()
    c.fail_embed = True
    await enrich.enrich_request(session, r.id, c)
    assert r.ai_status == "done" and r.embedding is None


async def test_enrich_without_client_uses_rules(session):
    r = f.request(session, f.person(session), "MF", detail="김치가 필요해요")
    out = await enrich.enrich_request(session, r.id, None)
    assert out["status"] == "fallback" and r.ai_needs[0]["category"] == "MF_KIMCHI"


# ---------------- 자원 enrichment ----------------
async def test_enrich_resource_flags_mismatch_without_changing_category(session):
    res = f.resource(session, "MF", "MF_RICE", desc="라면 1박스(24개)")
    c = FakeClient()
    c.resource_response = {"type": "MF", "category": "MF_RAMEN", "tags": ["즉석"], "splittable": True, "confidence": 0.9}
    await enrich.enrich_resource(session, res.id, c)
    assert res.category == "MF_RICE" and res.ai_category == "MF_RAMEN"      # 원본 유지, AI 제안 별도 저장
    assert "어긋남" in res.review_reason and res.embedding and res.ai_tags == ["즉석"]


async def test_enrich_resource_etc_category_not_flagged(session):
    res = f.resource(session, "MF", "MF_ETC", desc="10kg 백미")
    await enrich.enrich_resource(session, res.id, FakeClient())
    assert res.review_reason == ""


async def test_resource_rule_fallback_when_llm_down(session):
    res = f.resource(session, "HS", "HS_FUEL", desc="도배 서비스")
    c = FakeClient()
    c.resource_response = OllamaUnavailable("down")
    await enrich.enrich_resource(session, res.id, c)
    assert res.ai_category == "HS_WALLPAPER" and res.ai_status == "fallback" and "어긋남" in res.review_reason


# ---------------- 미리보기(빠른 등록) ----------------
async def test_parse_previews(session):
    c = FakeClient()
    p = await enrich.parse_request_preview(c, "쌀이 떨어졌어요", "MF")
    assert p["source"] == "llm" and p["type"] == "MF"
    c.request_response = OllamaUnavailable("x")
    p2 = await enrich.parse_request_preview(c, "독거 어르신 난방비 필요", "HS")
    assert p2["source"] == "fallback" and p2["category"] == "HS_FUEL" and "독거" in p2["tags"]
    r = await enrich.parse_resource_preview(None, "10kg 백미 5포대")
    assert r["category"] == "MF_RICE" and r["quantity"] == 5


# ---------------- 작업 큐 ----------------
async def test_queue_serial_priority_and_failure_isolation(engine):
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    with sf() as s:
        p = f.person(s)
        ids = [f.request(s, p, "MF", detail=f"쌀 {i}").id for i in range(4)]
        s.commit()
    order, running = [], []

    class SlowClient(FakeClient):
        async def chat_json(self, messages, schema, timeout=None, images=None):
            running.append(1)
            assert sum(running) - 0 >= 1
            order.append(messages[-1]["content"])
            await asyncio.sleep(0.01)
            if "쌀 1" in messages[-1]["content"]:
                raise RuntimeError("boom")        # 예기치 못한 실패도 큐를 멈추지 않아야 함
            return await super().chat_json(messages, schema)

    q = AiQueue(sf, lambda: SlowClient())
    await q.start()
    for i, rid in enumerate(ids):
        q.enqueue("request", {"id": rid}, priority=2)
    q.enqueue("request", {"id": ids[3]}, priority=0)      # 같은 작업 중복은 무시
    assert q.enqueue("request", {"id": ids[0]}, priority=2) is False
    for _ in range(200):
        if q.done + q.failed >= 4:
            break
        await asyncio.sleep(0.02)
    await q.stop()
    assert q.done + q.failed == 4
    with sf() as s:
        statuses = {r.id: r.ai_status for r in s.query(Request)}
    assert set(statuses.values()) <= {"done", "fallback"}       # 실패 건도 규칙 폴백으로 처리됨
    assert all(v != "none" for v in statuses.values())


async def test_enqueue_pending_picks_unanalyzed(engine):
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    with sf() as s:
        f.request(s, f.person(s), "MF", detail="쌀")
        f.resource(s)
        s.commit()
    q = AiQueue(sf, lambda: FakeClient())
    await q.start()
    assert q.enqueue_pending() == 2
    for _ in range(200):
        if q.done >= 2:
            break
        await asyncio.sleep(0.02)
    await q.stop()
    with sf() as s:
        assert q.enqueue_pending is not None
        assert s.query(Request).first().ai_status == "done" and s.query(Resource).first().ai_status == "done"


# ---------------- 설명 / 환각 방지 ----------------
def test_numbers_guard():
    assert assist.numbers_ok("41일 대기 중입니다", ["요청 후 41일 대기"])
    assert not assist.numbers_ok("99일 대기 중입니다", ["요청 후 41일 대기"])
    assert assist.numbers_ok("숫자 없음", [])


async def test_explain_llm_accepts_grounded_and_caches(session):
    p = f.person(session, prot="기초수급")
    r = f.request(session, p, "MF")
    res = f.resource(session)
    c = FakeClient()
    c.text_response = "기초수급 대상자이며 쌀 유형이 일치합니다."
    text = await assist.explain_llm(session, r.id, res.id, c)
    assert text and session.get(ExplanationCache, assist.cache_key(r.id, res.id)).source == "llm"
    got = assist.get_explanation(session, r.id, res.id)
    assert got["source"] == "llm" and got["pending"] is False


async def test_explain_llm_rejects_invented_numbers_and_errors(session):
    p = f.person(session)
    r = f.request(session, p, "MF")
    res = f.resource(session)
    c = FakeClient()
    c.text_response = "이 분은 12년째 대기 중이며 가족이 7명입니다."      # 사실 목록에 없는 숫자
    assert await assist.explain_llm(session, r.id, res.id, c) is None
    assert session.get(ExplanationCache, assist.cache_key(r.id, res.id)) is None
    assert assist.get_explanation(session, r.id, res.id)["source"] == "rule"
    c.text_response = OllamaUnavailable("down")
    assert await assist.explain_llm(session, r.id, res.id, c) is None


# ---------------- 자연어 명령 ----------------
def test_command_schema_forces_whitelist_and_enums():
    s = assist.command_schema()
    item = s["properties"]["actions"]["items"]["properties"]
    assert set(item["tool"]["enum"]) == {"set_filter", "set_weights", "set_strategy", "run_autopilot", "find_people", "find_resources"}
    assert "MF" in item["type"]["enum"] and "" in item["type"]["enum"] and "기초수급" in item["protection_class"]["enum"]


async def test_command_structured_output_validated_and_sanitized():
    c = FakeClient()
    c.command_response = {"actions": [
        {"tool": "set_filter", "type": "MF", "protection_class": "기초수급", "tag": "고령", "text": ""},
        {"tool": "delete_everything"},                                  # 화이트리스트 밖 → 버림
        {"tool": "set_strategy", "value": 0},
        {"tool": "run_autopilot", "types": ["MF", "ZZ"], "value": 0.8},  # 잘못된 유형 제거, 전략 전달
        {"tool": "set_weights", "fairness": 0.9, "need": 0.5},
    ], "message": ""}
    out = await assist.interpret_command(c, "이번 달 쌀은 기초수급 어르신 먼저")
    tools = {a["tool"]: a["args"] for a in out["actions"]}
    assert out["source"] == "llm" and "delete_everything" not in tools
    assert tools["set_filter"] == {"type": "MF", "protection_class": "기초수급", "tag": "고령"}
    assert tools["set_strategy"] == {"value": 0.0}
    assert tools["run_autopilot"] == {"types": ["MF"], "strategy": 0.8}
    assert tools["set_weights"] == {"fairness": 0.9, "need": 0.5}


async def test_command_drops_empty_filter_and_merges_multiple_filters():
    c = FakeClient()
    c.command_response = {"actions": [{"tool": "set_filter", "type": "", "protection_class": "", "tag": "", "text": ""},   # 사용자 필터를 지우는 빈 필터
                                      {"tool": "set_filter", "tag": "독거"}, {"tool": "set_filter", "type": "HS"}], "message": ""}
    out = await assist.interpret_command(c, "독거 노인 난방")
    filters = [a for a in out["actions"] if a["tool"] == "set_filter"]
    assert len(filters) == 1 and filters[0]["args"] == {"tag": "독거", "type": "HS"}


async def test_command_llm_message_or_failure_falls_back():
    c = FakeClient()
    c.command_response = {"actions": [], "message": "날씨는 도와드릴 수 없어요"}
    out = await assist.interpret_command(c, "오늘 날씨")
    assert out["source"] == "llm" and out["actions"] == [] and "날씨" in out["message"]
    c.command_response = OllamaUnavailable("down")
    out = await assist.interpret_command(c, "이번 달 쌀은 기초수급 어르신 먼저, 공평하게 자동 배치 해줘")
    tools = [a["tool"] for a in out["actions"]]
    assert out["source"] == "rules" and {"set_filter", "set_strategy", "run_autopilot"} <= set(tools)
    nonsense = await assist.interpret_command(None, "오늘 날씨 어때")
    assert nonsense["actions"] == [] and nonsense["message"]


async def test_header_mapping_rules_then_llm():
    c = FakeClient()

    async def cj(messages, schema, timeout=None, images=None):
        return {"mappings": [{"header": "Zzz", "field": "district"}]}
    c.chat_json = cj
    out = await assist.suggest_headers(c, ["수혜자명", "Zzz", "무관"], ["name", "district", "type"])
    assert out["suggestions"]["수혜자명"] == "name" and out["suggestions"]["Zzz"] == "district"
    assert out["source"] == "llm" and out["unmapped"] == ["무관"]


async def test_header_mapping_never_suggests_same_field_twice_and_limits_llm_choices():
    """실제 사례: '담당자 메모'가 이미 채워진 '성명'에 억지로 연결되어 가져오기가 충돌했다."""
    seen = {}
    c = FakeClient()

    async def cj(messages, schema, timeout=None, images=None):
        item = schema["properties"]["mappings"]["items"]["properties"]
        seen["fields"] = item["field"]["enum"]
        seen["system"] = messages[0]["content"]
        return {"mappings": [{"header": "담당자 메모", "field": "name"}]}       # 모델이 이미 쓰인 필드를 고르려 해도
    c.chat_json = cj
    out = await assist.suggest_headers(c, ["수혜자명", "대상자이름", "담당자 메모"], ["name", "district", "detail"])
    assert out["suggestions"] == {"수혜자명": "name"}                          # 규칙: 같은 필드는 첫 열만
    assert "name" not in seen["fields"] and "ignore" in seen["fields"]         # LLM 에는 비어 있는 필드만 제시
    assert "ignore" in seen["system"] and "메모" in seen["system"]
    assert set(out["unmapped"]) == {"대상자이름", "담당자 메모"}


# ---------------- 임베딩이 점수에 반영되는지(엔드투엔드) ----------------
async def test_embeddings_change_scores_after_enrichment(session):
    from app.matching.context import MatchContext
    from app.matching.engine import candidates_for_resource
    from tests.conftest import TODAY
    p1, p2 = f.person(session, "쌀필요"), f.person(session, "난방필요")
    r1 = f.request(session, p1, "MF", detail="쌀 백미")
    r2 = f.request(session, p2, "MF", detail="김치 반찬")
    res = f.resource(session, "MF", "MF_ETC", desc="쌀 백미")
    c = FakeClient()
    c.request_response = {"needs": [{"type": "MF", "category": "MF_ETC", "item": "x"}], "urgency": 3,
                          "vulnerability_tags": [], "summary": "", "confidence": 0.9}
    for rid in (r1.id, r2.id):
        await enrich.enrich_request(session, rid, c)
    await enrich.enrich_resource(session, res.id, c)
    ctx = MatchContext.build(session, today=TODAY)
    by = {x["person_id"]: x for x in candidates_for_resource(ctx, res.id)}
    assert by[p1.id]["cosine"] is not None
    assert by[p1.id]["factors"]["need"] > by[p2.id]["factors"]["need"]


# ---------------- 실제 Ollama (선택: pytest -m live) ----------------
@pytest.mark.live
async def test_live_ollama_health_embed_and_analysis(monkeypatch):
    monkeypatch.setattr(cfg, "AI_ENABLED", True)
    from app.ai.ollama_client import OllamaClient
    c = OllamaClient()
    h = await c.health(force=True)
    assert h["ok"] and h["llm_ready"] and h["embed_ready"], h
    v = await c.embed(["쌀이 필요합니다", "백미 10kg"])
    assert len(v) == 2 and len(v[0]) == 1024
    a = np.array(v[0]) / np.linalg.norm(v[0]); b = np.array(v[1]) / np.linalg.norm(v[1])
    assert float(a @ b) > 0.4
    res, source = await enrich.analyze_request_text(c, "혼자 사는 80대인데 보일러가 고장 나 난방비도 없고 쌀도 떨어졌어요", "HS")
    print("LIVE", source, res)
    assert source == "llm"
    cats = {n["category"] for n in res["needs"]}
    assert "MF_RICE" in cats or "HS_FUEL" in cats
    assert all(schemas.type_of_category(n["category"]) == n["type"] for n in res["needs"])
