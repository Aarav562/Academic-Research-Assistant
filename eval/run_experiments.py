"""Run RAG experiments.

    python -m eval.run_experiments --stage retrieval            # greedy sweep E0..E10 (fast)
    python -m eval.run_experiments --stage full --configs E0 FINAL FINAL_cited
    python -m eval.run_experiments --stage retrieval --configs SHIPPED   # the config in utils/config.py

Results: eval/results/runs/<name>.json, eval/results/sweep.json, eval/results/summary.md
"""
import argparse
import hashlib
import json
import statistics
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional

from eval import JUDGE_MODEL, RESULTS_DIR, TESTSET_PATH
from eval.configs import BASELINE, MIN_GAIN, STEPS
from eval.llm import CachedLLM
from eval.metrics import (KS, PRIMARY_K, citation_metrics, judge_answer_quality, judge_context,
                          judge_faithfulness, primary_retrieval_score, retrieval_metrics)
from eval.pipeline import EvalPipeline
from rag.settings import RAGSettings, app_settings

RUNS_DIR = RESULTS_DIR / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)
CONFIGS_PATH = RESULTS_DIR / "configs.json"
SWEEP_PATH = RESULTS_DIR / "sweep.json"

RETRIEVAL_KEYS = [f"recall@{PRIMARY_K}", f"mrr@{PRIMARY_K}", f"ndcg@{PRIMARY_K}", f"hit@{PRIMARY_K}",
                  f"precision@{PRIMARY_K}", f"paper_coverage@{PRIMARY_K}", "hit@1", "recall@5"]
GEN_KEYS = ["faithfulness", "answer_relevance", "answer_correctness", "citation_accuracy", "has_citation",
            "refusal_accuracy", "false_refusal", "context_precision", "context_recall"]


# ------------------------------------------------------------------ helpers
def load_testset() -> Dict[str, Any]:
    if not TESTSET_PATH.exists():
        raise SystemExit("No test set. Run: python -m eval.build_testset")
    data = json.loads(TESTSET_PATH.read_text(encoding="utf-8"))
    data["hash"] = hashlib.sha1(json.dumps(data["items"], sort_keys=True).encode()).hexdigest()[:10]
    return data


def load_configs() -> Dict[str, Dict[str, Any]]:
    return json.loads(CONFIGS_PATH.read_text()) if CONFIGS_PATH.exists() else {}


def register(name: str, settings: RAGSettings) -> None:
    cfgs = load_configs()
    cfgs[name] = settings.to_dict()
    CONFIGS_PATH.write_text(json.dumps(cfgs, indent=2))


def resolve(name: str) -> RAGSettings:
    if name == "SHIPPED":
        s = app_settings()
        register("SHIPPED", s)
        return s
    if name == "E0":
        return BASELINE
    cfgs = load_configs()
    if name not in cfgs:
        raise SystemExit(f"Unknown config '{name}'. Known: {', '.join(cfgs) or '(run the retrieval sweep first)'}")
    return RAGSettings.from_dict(cfgs[name])


def mean(values) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return statistics.fmean(vals) if vals else None


def aggregate(per_q: List[Dict[str, Any]], keys: List[str]) -> Dict[str, Any]:
    agg = {k: mean(q["metrics"].get(k) for q in per_q) for k in keys}
    by_type = defaultdict(list)
    for q in per_q:
        by_type[q["type"]].append(q)
    agg["by_type"] = {t: {k: mean(q["metrics"].get(k) for q in qs) for k in keys} | {"n": len(qs)}
                      for t, qs in by_type.items()}
    return agg


def _run_path(name: str, stage: str):
    return RUNS_DIR / f"{name}{'__full' if stage == 'full' else ''}.json"


# ---------------------------------------------------------- retrieval stage
def run_retrieval(name: str, settings: RAGSettings, testset: Dict[str, Any], force: bool = False) -> Dict[str, Any]:
    path = _run_path(name, "retrieval")
    if path.exists() and not force:
        cached = json.loads(path.read_text())
        if cached["settings"] == settings.to_dict() and cached["testset_hash"] == testset["hash"]:
            return cached
    register(name, settings)
    print(f"  [{name}] retrieval ...")
    pipe = EvalPipeline(settings)
    max_k = max(KS)
    per_q = []
    for item in testset["items"]:
        if item["type"] == "unanswerable":
            continue
        k_settings = settings.with_(top_k=max(settings.top_k, max_k))
        pipe.retriever.s = k_settings  # retrieve 10 so metrics at several cut-offs come from one list
        r = pipe.retrieve(item["question"])
        pipe.retriever.s = settings
        per_q.append({
            "id": item["id"], "type": item["type"],
            "retrieved": [{k: c["metadata"][k] for k in ("source", "page", "chunk_id", "score")} for c in r["chunks"]],
            "metrics": retrieval_metrics(r["chunks"], item["gold"]) | {"retrieval_latency": r["retrieval_latency"]},
        })
    keys = list(per_q[0]["metrics"].keys())
    agg = aggregate(per_q, keys)
    agg["primary"] = primary_retrieval_score(agg)
    run = {"name": name, "stage": "retrieval", "settings": settings.to_dict(), "testset_hash": testset["hash"],
           "aggregate": agg, "per_question": per_q, "created": time.strftime("%Y-%m-%d %H:%M")}
    path.write_text(json.dumps(run, indent=1))
    print(f"  [{name}] primary={agg['primary']:.4f} recall@8={agg['recall@8']:.3f} mrr@8={agg['mrr@8']:.3f} "
          f"ndcg@8={agg['ndcg@8']:.3f}")
    return run


def sweep(testset: Dict[str, Any], force: bool = False) -> None:
    best_name, best = "E0", BASELINE
    best_run = run_retrieval("E0", BASELINE, testset, force)
    log = [{"step": "E0", "description": "Baseline (original app)", "tried": [
        {"name": "E0", "changes": {}, "primary": best_run["aggregate"]["primary"]}],
        "adopted": "E0", "best_after": "E0", "primary_after": best_run["aggregate"]["primary"]}]
    for step, desc, variants in STEPS:
        print(f"\n== {step}: {desc} (current best {best_name} = {best_run['aggregate']['primary']:.4f})")
        tried, winner = [], None
        for suffix, changes in variants:
            name = f"{step}{suffix}"
            settings = best.with_(**changes)
            try:
                run = run_retrieval(name, settings, testset, force)
            except Exception as e:  # e.g. embedding model not pulled
                print(f"  [{name}] FAILED: {e}")
                tried.append({"name": name, "changes": changes, "error": str(e)})
                continue
            tried.append({"name": name, "changes": changes, "primary": run["aggregate"]["primary"]})
            if run["aggregate"]["primary"] >= best_run["aggregate"]["primary"] + MIN_GAIN and (
                    winner is None or run["aggregate"]["primary"] > winner[2]["aggregate"]["primary"]):
                winner = (name, settings, run)
        if winner:
            best_name, best, best_run = winner
            print(f"  -> adopted {best_name}")
        else:
            print("  -> no improvement, keeping", best_name)
        log.append({"step": step, "description": desc, "tried": tried, "adopted": winner[0] if winner else None,
                    "best_after": best_name, "primary_after": best_run["aggregate"]["primary"]})
    register("FINAL", best)
    register("FINAL_cited", best.with_(prompt_style="cited"))
    SWEEP_PATH.write_text(json.dumps({"final": best_name, "final_settings": best.to_dict(), "steps": log}, indent=2))
    print(f"\nFINAL = {best_name}: {best.to_dict()}")


# --------------------------------------------------------------- full stage
def run_full(names: List[str], testset: Dict[str, Any], context_metrics: bool = False) -> None:
    items = testset["items"]
    # Phase A: retrieval + generation for every config (generator model stays loaded)
    staged = {}
    for name in names:
        settings = resolve(name)
        register(name, settings)
        path = _run_path(name, "full")
        prev = json.loads(path.read_text()) if path.exists() else None
        if prev and (prev["settings"] != settings.to_dict() or prev["testset_hash"] != testset["hash"]):
            prev = None
        done = {q["id"]: q for q in (prev or {}).get("per_question", [])}
        print(f"\n[{name}] retrieval + generation for {len(items)} questions")
        pipe = EvalPipeline(settings)
        per_q = []
        for n, item in enumerate(items, 1):
            if item["id"] in done and "answer" in done[item["id"]]:
                per_q.append(done[item["id"]])
                continue
            r = pipe.retrieve(item["question"])
            g = pipe.generate(item["question"], r["chunks"])
            metrics = {"retrieval_latency": r["retrieval_latency"],
                       "generation_latency": g["generation_latency"],
                       "total_latency": r["retrieval_latency"] + g["generation_latency"],
                       "prompt_tokens": g["prompt_tokens"] + r["transform_tokens"],
                       "output_tokens": g["output_tokens"]}
            if item["type"] != "unanswerable":
                metrics |= retrieval_metrics(r["chunks"], item["gold"])
            metrics |= citation_metrics(g["answer"], r["chunks"])
            per_q.append({"id": item["id"], "type": item["type"], "question": item["question"],
                          "answer": g["answer"], "chunks": r["chunks"], "metrics": metrics})
            if n % 10 == 0:
                print(f"   {n}/{len(items)}")
                _save_full(name, settings, testset, per_q)
        staged[name] = (settings, per_q)
        _save_full(name, settings, testset, per_q)

    # Phase B: judge everything (judge model stays loaded)
    judge = CachedLLM(JUDGE_MODEL, json_mode=True)
    by_id = {it["id"]: it for it in items}
    for name, (settings, per_q) in staged.items():
        print(f"\n[{name}] judging with {JUDGE_MODEL}")
        t0 = time.perf_counter()
        for n, q in enumerate(per_q, 1):
            if q.get("judged") and (not context_metrics or "context_precision" in q["metrics"]):
                continue
            item = by_id[q["id"]]
            m = q["metrics"]
            try:
                aq = judge_answer_quality(judge, item["question"], item["reference_answer"], q["answer"])
                m.update({k: aq[k] for k in ("answer_relevance", "answer_correctness")})
                q["judge_reason"] = aq["judge_reason"]
                if item["type"] == "unanswerable":
                    m["refusal_accuracy"] = float(aq["refused"])
                    m["answer_correctness"] = float(aq["refused"])  # correct behaviour == refusing
                else:
                    m["false_refusal"] = float(aq["refused"])
                    fa = judge_faithfulness(judge, q["answer"], q["chunks"])
                    m["faithfulness"] = fa["faithfulness"]
                    q["claims"] = fa["claims"]
                    if context_metrics:
                        m |= judge_context(judge, item["question"], item["reference_answer"], q["chunks"])
                q["judged"] = True
            except Exception as e:
                print(f"   judge error on {q['id']}: {e}")
            if n % 10 == 0:
                el = time.perf_counter() - t0
                print(f"   {n}/{len(per_q)} ({el / 60:.1f} min)")
                _save_full(name, settings, testset, per_q)
        _save_full(name, settings, testset, per_q)
        agg = json.loads(_run_path(name, "full").read_text())["aggregate"]
        print(f"[{name}] " + "  ".join(f"{k}={agg[k]:.3f}" for k in GEN_KEYS[:5] if agg.get(k) is not None))


def _save_full(name, settings, testset, per_q) -> None:
    keys = sorted({k for q in per_q for k in q["metrics"]})
    agg = aggregate(per_q, keys)
    answerable = [q for q in per_q if q["type"] != "unanswerable"]
    if answerable and f"recall@{PRIMARY_K}" in answerable[0]["metrics"]:
        agg["primary"] = primary_retrieval_score(aggregate(answerable, [f"recall@{PRIMARY_K}", f"mrr@{PRIMARY_K}"]))
    run = {"name": name, "stage": "full", "settings": settings.to_dict(), "testset_hash": testset["hash"],
           "aggregate": agg, "per_question": per_q, "created": time.strftime("%Y-%m-%d %H:%M")}
    _run_path(name, "full").write_text(json.dumps(run, indent=1))


# ------------------------------------------------------------------ summary
def _fmt(v, pct=False) -> str:
    if v is None:
        return "–"
    return f"{v * 100:.1f}" if pct else f"{v:.3f}"


def write_summary() -> None:
    lines = ["# RAG experiment summary", ""]
    if SWEEP_PATH.exists():
        sweep_data = json.loads(SWEEP_PATH.read_text())
        lines += ["## Retrieval sweep (greedy forward selection)", "",
                  f"Primary score = 0.5·Recall@{PRIMARY_K} + 0.5·MRR@{PRIMARY_K}; a variant is adopted only if it "
                  f"beats the current best by ≥ {MIN_GAIN}. All values in %.", "",
                  "| Step | Config | Change | Primary | Recall@8 | MRR@8 | nDCG@8 | Hit@1 | Paper cov.@8 | Latency (s) | Adopted |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for st in sweep_data["steps"]:
            for t in st["tried"]:
                if "error" in t:
                    lines.append(f"| {st['step']} | {t['name']} | {t['changes']} | failed | | | | | | | |")
                    continue
                run = json.loads(_run_path(t["name"], "retrieval").read_text())
                a = run["aggregate"]
                change = ", ".join(f"{k}={v}" for k, v in t["changes"].items()) or "—"
                lines.append(
                    f"| {st['step']} | {t['name']} | {change} | {_fmt(a['primary'], 1)} | {_fmt(a['recall@8'], 1)} | "
                    f"{_fmt(a['mrr@8'], 1)} | {_fmt(a['ndcg@8'], 1)} | {_fmt(a['hit@1'], 1)} | "
                    f"{_fmt(a['paper_coverage@8'], 1)} | {a['retrieval_latency']:.2f} | "
                    f"{'✅' if st['adopted'] == t['name'] else ''} |")
        lines += ["", f"**Final retrieval config:** `{sweep_data['final']}`", "",
                  "```json", json.dumps(sweep_data["final_settings"], indent=2), "```", ""]

    full_runs = sorted(RUNS_DIR.glob("*__full.json"))
    if full_runs:
        lines += ["## End-to-end (generation + LLM judge)", "",
                  f"Judge: `{JUDGE_MODEL}`; generator: `llama3.2`. Values in % except latency.", "",
                  "| Config | Recall@8 | Faithfulness | Answer relevance | Answer correctness | Citation acc. | "
                  "Refusal acc. (unanswerable) | False refusals | Latency (s) | Prompt tokens |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for p in full_runs:
            a = json.loads(p.read_text())["aggregate"]
            lines.append(
                f"| {p.stem.replace('__full', '')} | {_fmt(a.get('recall@8'), 1)} | {_fmt(a.get('faithfulness'), 1)} | "
                f"{_fmt(a.get('answer_relevance'), 1)} | {_fmt(a.get('answer_correctness'), 1)} | "
                f"{_fmt(a.get('citation_accuracy'), 1)} | {_fmt(a.get('refusal_accuracy'), 1)} | "
                f"{_fmt(a.get('false_refusal'), 1)} | {a.get('total_latency', 0):.1f} | {a.get('prompt_tokens', 0):.0f} |")
        lines.append("")
    (RESULTS_DIR / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {RESULTS_DIR / 'summary.md'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["retrieval", "full", "summary"], default="retrieval")
    ap.add_argument("--configs", nargs="*", help="config names (default: full greedy sweep for retrieval)")
    ap.add_argument("--context-metrics", action="store_true", help="also judge context precision/recall")
    ap.add_argument("--force", action="store_true", help="ignore cached retrieval runs")
    args = ap.parse_args()
    if args.stage != "summary":
        testset = load_testset()
        if args.stage == "retrieval":
            if args.configs:
                for name in args.configs:
                    run_retrieval(name, resolve(name), testset, args.force)
            else:
                sweep(testset, args.force)
        else:
            run_full(args.configs or ["E0", "FINAL", "FINAL_cited"], testset, args.context_metrics)
    write_summary()


if __name__ == "__main__":
    main()
