"""AI 정확도 회귀 평가(느림: 40건 × ~7초). 실행: pytest -m live tests/test_ai_eval.py -s
결과는 var/ai_eval_report.json 에 저장된다."""
import json
import time

import pytest

import app.config as cfg
from app.ai import enrich, fallback_rules
from app.ai.ollama_client import OllamaClient
from tests.ai_eval_set import EVAL


def score(results):
    n = len(results)
    type_ok = sum(1 for r in results if r["type_ok"])
    cat_ok = sum(1 for r in results if r["cat_ok"])
    urg_ok = sum(1 for r in results if r["urgency_ok"])
    return {"n": n, "type_acc": round(type_ok / n, 3), "category_acc": round(cat_ok / n, 3), "urgency_acc": round(urg_ok / n, 3)}


def judge(text, hint, exp_types, exp_cats, urg, res):
    types = {n["type"] for n in res["needs"]}
    cats = {n["category"] for n in res["needs"]}
    return {"text": text, "got_types": sorted(types), "got_cats": sorted(cats), "urgency": res["urgency"],
            "type_ok": bool(types & exp_types) and types <= (exp_types | {hint}),
            "cat_ok": bool(cats & exp_cats), "urgency_ok": urg[0] <= res["urgency"] <= urg[1]}


def test_rule_fallback_baseline_accuracy():
    """LLM 없이 규칙만으로의 하한선 — 폴백이 최소한의 품질을 내는지 확인."""
    results = []
    for text, hint, et, ec, urg in EVAL:
        results.append(judge(text, hint, et, ec, urg, fallback_rules.classify_request(text, hint)))
    sc = score(results)
    print("RULES", sc)
    assert sc["type_acc"] >= 0.80, sc
    assert sc["category_acc"] >= 0.60, sc


@pytest.mark.live
async def test_live_model_meets_plan_targets(monkeypatch):
    monkeypatch.setattr(cfg, "AI_ENABLED", True)
    c = OllamaClient()
    assert (await c.health(force=True))["llm_ready"]
    results, t0 = [], time.perf_counter()
    for text, hint, et, ec, urg in EVAL:
        res, source = await enrich.analyze_request_text(c, text, hint)
        r = judge(text, hint, et, ec, urg, res)
        r["source"] = source
        results.append(r)
    sc = score(results)
    sc["llm_calls"] = sum(1 for r in results if r["source"] == "llm")
    sc["seconds"] = round(time.perf_counter() - t0, 1)
    print("LIVE", sc)
    import pathlib
    out = pathlib.Path(cfg.DATA_DIR) / "ai_eval_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"score": sc, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in results:
        if not (r["type_ok"] and r["cat_ok"]):
            print("  MISS", r["text"], "→", r["got_types"], r["got_cats"])
    assert sc["llm_calls"] >= len(EVAL) * 0.9, "LLM 응답이 너무 자주 폴백됨"
    assert sc["type_acc"] >= 0.90, sc            # 계획서 P2 목표
    assert sc["category_acc"] >= 0.75, sc
