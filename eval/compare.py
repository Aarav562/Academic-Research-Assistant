"""Measure how much a candidate configuration improves on the baseline, with statistics.

    python -m eval.compare --baseline E0 --candidate FINAL
    python -m eval.compare --baseline E0 --candidate SHIPPED --stage retrieval

Produces eval/results/improvement_report.md and eval/results/improvement.png.
"""
import argparse
import json
import textwrap
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.stats import binomtest, wilcoxon

from eval import RESULTS_DIR, TESTSET_PATH
from eval.run_experiments import RUNS_DIR, SWEEP_PATH

N_BOOT = 1000
LOWER_IS_BETTER = {"retrieval_latency", "generation_latency", "total_latency", "prompt_tokens", "output_tokens",
                   "false_refusal"}
COST_KEYS = ["retrieval_latency", "generation_latency", "total_latency", "prompt_tokens", "output_tokens"]
QUALITY_ORDER = [
    "recall@8", "mrr@8", "ndcg@8", "hit@8", "hit@1", "recall@5", "precision@8", "paper_coverage@8",
    "faithfulness", "answer_correctness", "answer_relevance", "citation_accuracy", "has_citation",
    "refusal_accuracy", "false_refusal", "context_precision", "context_recall",
]
LABELS = {
    "recall@8": "Recall@8", "mrr@8": "MRR@8", "ndcg@8": "nDCG@8", "hit@8": "Hit@8", "hit@1": "Hit@1",
    "recall@5": "Recall@5", "precision@8": "Precision@8 (page)", "paper_coverage@8": "Paper coverage@8",
    "faithfulness": "Faithfulness", "answer_correctness": "Answer correctness",
    "answer_relevance": "Answer relevance", "citation_accuracy": "Citation accuracy",
    "has_citation": "Answers with citations", "refusal_accuracy": "Refusal accuracy (unanswerable)",
    "false_refusal": "False refusals (answerable)", "context_precision": "Context precision (judge)",
    "context_recall": "Context recall (judge)", "retrieval_latency": "Retrieval latency (s)",
    "generation_latency": "Generation latency (s)", "total_latency": "End-to-end latency (s)",
    "prompt_tokens": "Prompt tokens / query", "output_tokens": "Output tokens / query",
}


def load_run(name: str, stage: str) -> Dict[str, Any]:
    full = RUNS_DIR / f"{name}__full.json"
    ret = RUNS_DIR / f"{name}.json"
    if stage in ("auto", "full") and full.exists():
        return json.loads(full.read_text())
    if stage in ("auto", "retrieval") and ret.exists():
        return json.loads(ret.read_text())
    raise SystemExit(f"No {stage} run for '{name}'. Run eval.run_experiments first.")


def paired(base: Dict, cand: Dict, key: str) -> Tuple[List[str], np.ndarray, np.ndarray]:
    b = {q["id"]: q["metrics"].get(key) for q in base["per_question"]}
    c = {q["id"]: q["metrics"].get(key) for q in cand["per_question"]}
    ids = [i for i in b if i in c and b[i] is not None and c[i] is not None]
    return ids, np.array([b[i] for i in ids], float), np.array([c[i] for i in ids], float)


def compare_metric(bv: np.ndarray, cv: np.ndarray, seed: int = 0) -> Dict[str, Any]:
    diff = cv - bv
    rng = np.random.default_rng(seed)
    boots = diff[rng.integers(0, len(diff), size=(N_BOOT, len(diff)))].mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    binary = set(np.unique(np.concatenate([bv, cv]))) <= {0.0, 1.0}
    if binary:
        b_only = int(((bv == 1) & (cv == 0)).sum())
        c_only = int(((bv == 0) & (cv == 1)).sum())
        p = binomtest(min(b_only, c_only), b_only + c_only, 0.5).pvalue if b_only + c_only else 1.0
        test = "McNemar (exact)"
    else:
        p = wilcoxon(diff, zero_method="zsplit").pvalue if np.any(diff != 0) else 1.0
        test = "Wilcoxon signed-rank"
    base_mean, cand_mean = float(bv.mean()), float(cv.mean())
    return {
        "n": len(diff), "baseline": base_mean, "candidate": cand_mean, "delta": cand_mean - base_mean,
        "rel": (cand_mean - base_mean) / base_mean if base_mean else None,
        "ci": (float(lo), float(hi)), "p": float(p), "test": test,
        "significant": bool((lo > 0 or hi < 0) and p < 0.05),
    }


def _pct(v: Optional[float]) -> str:
    return "–" if v is None else f"{v * 100:.1f}"


def _verdict(key: str, r: Dict[str, Any]) -> str:
    if not r["significant"]:
        return "≈ not significant"
    better = r["delta"] < 0 if key in LOWER_IS_BETTER else r["delta"] > 0
    return "✅ better" if better else "⚠️ worse"


def cumulative_table(stop_at: Optional[str] = None) -> List[Dict[str, Any]]:
    """Adopted sweep steps, truncated at ``stop_at`` when it is one of them."""
    if not SWEEP_PATH.exists():
        return []
    rows = []
    for st in json.loads(SWEEP_PATH.read_text())["steps"]:
        if st["adopted"] is None:
            continue
        run = json.loads((RUNS_DIR / f"{st['adopted']}.json").read_text())
        a = run["aggregate"]
        change = next((t["changes"] for t in st["tried"] if t["name"] == st["adopted"]), {})
        rows.append({"step": st["step"], "name": st["adopted"], "description": st["description"], "changes": change,
                     "primary": a["primary"], "recall@8": a["recall@8"], "mrr@8": a["mrr@8"], "ndcg@8": a["ndcg@8"]})
        if st["adopted"] == stop_at:
            break
    return rows


def make_chart(results: Dict[str, Dict], cumulative: List[Dict], base_name: str, cand_name: str, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e1e0d9"
    BLUE, RED = "#2a78d6", "#e34948"  # reference palette: slot 1 / slot 8
    keys = [k for k in QUALITY_ORDER if k in results]
    fig_h = 1.2 + 0.42 * len(keys) + (3.6 if cumulative else 0)
    fig = plt.figure(figsize=(10, fig_h), facecolor=SURFACE)
    gs = fig.add_gridspec(2 if cumulative else 1, 1, height_ratios=[0.42 * len(keys) + 1, 3.4][: 2 if cumulative else 1],
                          hspace=0.45)

    # --- forest plot: change in percentage points with 95% bootstrap CI
    ax = fig.add_subplot(gs[0])
    ax.set_facecolor(SURFACE)
    ys = np.arange(len(keys))[::-1]
    for y, k in zip(ys, keys):
        r = results[k]
        d, (lo, hi) = r["delta"] * 100, (r["ci"][0] * 100, r["ci"][1] * 100)
        good = (d < 0) if k in LOWER_IS_BETTER else (d > 0)
        color = (BLUE if good else RED) if r["significant"] else INK2
        ax.plot([lo, hi], [y, y], color=color, lw=2, solid_capstyle="round")
        ax.plot(d, y, "o", ms=8, color=color, mec=SURFACE, mew=2, zorder=3)
        ax.text(1.01, y, f"{_pct(r['baseline'])} → {_pct(r['candidate'])}", transform=ax.get_yaxis_transform(),
                va="center", ha="left", fontsize=9, color=INK)
    ax.axvline(0, color=INK2, lw=1)
    ax.set_yticks(ys, [LABELS.get(k, k) for k in keys], fontsize=9, color=INK)
    ax.set_xlabel("Change (percentage points), dot = mean Δ, line = 95% bootstrap CI", fontsize=9, color=INK2)
    ax.set_title(f"{cand_name} vs {base_name}: per-metric improvement (blue = significant gain, "
                 f"red = significant loss, grey = n.s.)", fontsize=10.5, color=INK, loc="left")
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, length=0)

    # --- waterfall of the primary retrieval score across adopted steps
    if cumulative:
        ax2 = fig.add_subplot(gs[1])
        ax2.set_facecolor(SURFACE)
        prev = None
        labels = []
        for i, row in enumerate(cumulative):
            val = row["primary"] * 100
            if prev is None:
                ax2.bar(i, val, width=0.7, color=INK2, edgecolor=SURFACE, linewidth=2)
                ax2.text(i, val + 0.8, f"{val:.1f}", ha="center", fontsize=9, color=INK)
            else:
                gain = val - prev
                ax2.bar(i, gain, bottom=prev, width=0.7, color=BLUE if gain >= 0 else RED, edgecolor=SURFACE,
                        linewidth=2)
                ax2.text(i, max(val, prev) + 0.8, f"{gain:+.1f}", ha="center", fontsize=9, color=INK)
            prev = val
            labels.append(f"{row['name']}\n" + textwrap.fill(row["description"], 13, break_long_words=False))
        ax2.bar(len(cumulative), prev, width=0.7, color=BLUE, edgecolor=SURFACE, linewidth=2)
        ax2.text(len(cumulative), prev + 0.8, f"{prev:.1f}", ha="center", fontsize=9, color=INK, fontweight="bold")
        labels.append(f"{cand_name}\n(final)")
        ax2.set_xticks(range(len(labels)), labels, fontsize=7.5, color=INK2)
        ax2.set_ylabel("Primary score (%)", fontsize=9, color=INK2)
        ax2.set_title("Cumulative retrieval gain by adopted step (0.5·Recall@8 + 0.5·MRR@8)", fontsize=10.5,
                      color=INK, loc="left")
        lo_y = min(r["primary"] for r in cumulative) * 100
        ax2.set_ylim(max(0, lo_y - 15), min(100, prev + 8))
        ax2.grid(axis="y", color=GRID, lw=0.8)
        ax2.set_axisbelow(True)
        for s in ("top", "right", "left"):
            ax2.spines[s].set_visible(False)
        ax2.spines["bottom"].set_color(GRID)
        ax2.tick_params(colors=INK2, length=0)

    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default="E0")
    ap.add_argument("--candidate", default="FINAL")
    ap.add_argument("--stage", choices=["auto", "full", "retrieval"], default="auto")
    ap.add_argument("--out", default="improvement")
    args = ap.parse_args()

    base, cand = load_run(args.baseline, args.stage), load_run(args.candidate, args.stage)
    if base["testset_hash"] != cand["testset_hash"]:
        raise SystemExit("Runs used different test sets; results are not comparable.")
    testset = {it["id"]: it for it in json.loads(TESTSET_PATH.read_text(encoding="utf-8"))["items"]}

    keys = sorted({k for q in base["per_question"] for k in q["metrics"]} &
                  {k for q in cand["per_question"] for k in q["metrics"]})
    results = {}
    for k in keys:
        ids, bv, cv = paired(base, cand, k)
        if len(ids) >= 5:
            results[k] = compare_metric(bv, cv)

    L = [f"# Improvement report: `{args.candidate}` vs `{args.baseline}`", "",
         f"Stage: **{base['stage']}** · questions: {len(testset)} · paired bootstrap with {N_BOOT} resamples · "
         "McNemar exact test for hit/miss metrics, Wilcoxon signed-rank for graded ones. "
         "\"Significant\" = 95% CI excludes 0 **and** p < 0.05.", ""]

    L += ["## Headline", ""]
    for k in ["recall@8", "mrr@8", "faithfulness", "answer_correctness", "refusal_accuracy"]:
        if k in results:
            r = results[k]
            rel = f" ({r['rel'] * 100:+.0f}% relative)" if r["rel"] is not None else ""
            L.append(f"- **{LABELS[k]}**: {_pct(r['baseline'])}% → {_pct(r['candidate'])}% "
                     f"(**{r['delta'] * 100:+.1f} pts**{rel}; 95% CI {r['ci'][0] * 100:+.1f} … "
                     f"{r['ci'][1] * 100:+.1f}; p = {r['p']:.3g}) {_verdict(k, r)}")
    L.append("")

    L += ["## All quality metrics", "",
          "| Metric | n | Baseline | Candidate | Δ (pts) | Relative | 95% CI of Δ | p | Test | Verdict |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for k in [k for k in QUALITY_ORDER if k in results]:
        r = results[k]
        rel = f"{r['rel'] * 100:+.1f}%" if r["rel"] is not None else "–"
        L.append(f"| {LABELS[k]} | {r['n']} | {_pct(r['baseline'])} | {_pct(r['candidate'])} | "
                 f"{r['delta'] * 100:+.1f} | {rel} | [{r['ci'][0] * 100:+.1f}, {r['ci'][1] * 100:+.1f}] | "
                 f"{r['p']:.3g} | {r['test']} | {_verdict(k, r)} |")
    L.append("")

    cost = [k for k in COST_KEYS if k in results]
    if cost:
        L += ["## Cost and latency", "",
              "Latencies replay the original (uncached) timing of every LLM call; measured on a laptop "
              "(i5-12500H, RTX 3050 4 GB).", "",
              "| Metric | Baseline | Candidate | Δ | Relative | 95% CI of Δ | Verdict |", "|---|---|---|---|---|---|---|"]
        for k in cost:
            r = results[k]
            rel = f"{r['rel'] * 100:+.1f}%" if r["rel"] is not None else "–"
            L.append(f"| {LABELS[k]} | {r['baseline']:.2f} | {r['candidate']:.2f} | {r['delta']:+.2f} | {rel} | "
                     f"[{r['ci'][0]:+.2f}, {r['ci'][1]:+.2f}] | {_verdict(k, r)} |")
        L.append("")

    # by question type
    type_keys = [k for k in ["recall@8", "mrr@8", "paper_coverage@8", "faithfulness", "answer_correctness",
                             "refusal_accuracy"] if k in results]
    types = sorted({q["type"] for q in base["per_question"]})
    L += ["## By question type", "", "| Type | n | " + " | ".join(f"{LABELS[k]} (base → cand)" for k in type_keys) + " |",
          "|---|---|" + "---|" * len(type_keys)]
    for t in types:
        cells = []
        n = sum(q["type"] == t for q in base["per_question"])
        for k in type_keys:
            bq = {q["id"]: q["metrics"].get(k) for q in base["per_question"] if q["type"] == t}
            cq = {q["id"]: q["metrics"].get(k) for q in cand["per_question"] if q["type"] == t}
            ids = [i for i in bq if bq[i] is not None and cq.get(i) is not None]
            if ids:
                bm, cm = np.mean([bq[i] for i in ids]), np.mean([cq[i] for i in ids])
                cells.append(f"{bm * 100:.1f} → {cm * 100:.1f} ({(cm - bm) * 100:+.1f})")
            else:
                cells.append("–")
        L.append(f"| {t} | {n} | " + " | ".join(cells) + " |")
    L.append("")

    # cumulative contribution
    cumulative = cumulative_table(stop_at=args.candidate)
    # The step waterfall only describes this comparison when it starts at the sweep's baseline
    # and ends on an adopted sweep step; otherwise its bars would not match the two runs.
    if not (cumulative and cumulative[0]["name"] == args.baseline and cumulative[-1]["name"] == args.candidate):
        cumulative = []
    if cumulative:
        L += ["## Contribution of each adopted step (retrieval sweep)", "",
              "| Step | Config | Change | Primary | Δ primary | Recall@8 | MRR@8 | nDCG@8 |", "|---|---|---|---|---|---|---|---|"]
        prev = None
        for row in cumulative:
            d = "–" if prev is None else f"{(row['primary'] - prev) * 100:+.1f}"
            change = ", ".join(f"{k}={v}" for k, v in row["changes"].items()) or "baseline"
            L.append(f"| {row['step']} {row['description']} | {row['name']} | {change} | {_pct(row['primary'])} | {d} | "
                     f"{_pct(row['recall@8'])} | {_pct(row['mrr@8'])} | {_pct(row['ndcg@8'])} |")
            prev = row["primary"]
        L.append("")

    # flips
    if "hit@8" in results:
        ids, bv, cv = paired(base, cand, "hit@8")
        fixed = [i for i, b, c in zip(ids, bv, cv) if b == 0 and c == 1]
        broken = [i for i, b, c in zip(ids, bv, cv) if b == 1 and c == 0]
        L += ["## Per-question changes (Hit@8)", "",
              f"- **Fixed** (miss → hit): {len(fixed)}", f"- **Regressed** (hit → miss): {len(broken)}", ""]
        for title, lst in (("Fixed examples", fixed[:8]), ("Regressions", broken)):
            if lst:
                L.append(f"**{title}:**")
                for i in lst:
                    L.append(f"- `{i}` ({testset[i]['type']}) {testset[i]['question']}")
                L.append("")

    png = RESULTS_DIR / f"{args.out}.png"
    make_chart(results, cumulative, args.baseline, args.candidate, png)
    L += [f"![improvement chart]({png.name})", ""]
    out = RESULTS_DIR / f"{args.out}_report.md"
    out.write_text("\n".join(L), encoding="utf-8")
    json.dump({k: v for k, v in results.items()}, open(RESULTS_DIR / f"{args.out}.json", "w"), indent=2)
    print("\n".join(L[:14]))
    print(f"\nWrote {out} and {png}")


if __name__ == "__main__":
    main()
