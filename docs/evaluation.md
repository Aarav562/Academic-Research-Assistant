# Evaluation

## Citations, links and research approaches

A small check of what the app shows people: 12 questions, 17 notes with 8 links a reader would make, and 6 topics for research approaches, all about the 8 papers listed below. Claude, the AI model that also wrote this app, made the judgments, and no person has checked them. Treat the numbers as a rough guide.

| | `llama3.2` (3B) | `qwen3:8b` |
|---|---|---|
| Cited claims in answers that the passage supports | 17 of 19 | not tested |
| Suggested links that are meaningful | 1 of 8 | 5 of 6 |
| Expected links that were suggested | 0 of 8 | 4 of 8 |
| Cited facts in approaches that the passage supports | 68 of 71 | 106 of 107 |
| Sound approaches, from notes and their links | 3 of 14 | 12 of 18 |
| Sound approaches, from the papers alone | 4 of 17 | 12 of 18 |

An approach is sound if it fits the notes, asks something these papers don't already answer, and names a test that could prove it wrong.

- **Use a model with 8B parameters or more for links and approaches** (`RESEARCH_MODEL`). On a 4 GB GPU, `qwen3:8b` took about 15 seconds per pair of notes and 5 minutes for a set of approaches, against 6 seconds and 1 minute with `llama3.2`.
- **Notes and links didn't lead to better approaches** than giving only the titles of the notes and searching the papers for them.
- The most common fault with `qwen3:8b` is a question that one of the papers already answers (10 of 36 approaches).
- Both questions that the papers can't answer were answered from the web, without a citation from the papers.

Every item with its judgment and reason is in [`eval/results/workspace/`](../eval/results/workspace/report.md). To repeat it, start the app and run:

```bash
python -m eval.download_papers
python -m eval.workspace_eval chat
python -m eval.workspace_eval links --label qwen3:8b        # the label should name the app's RESEARCH_MODEL
python -m eval.workspace_eval approaches --label qwen3:8b
# judge to_judge.json in judgments.json, then:
python -m eval.workspace_eval report
```

## Retrieval

ARA's retrieval pipeline was benchmarked and tuned with the `eval/` package. The benchmark uses 8 arXiv papers (Transformer, BERT, Sentence-BERT, DPR, ColBERT, RAG, LoRA, ReAct) and 80 test questions: 35 factual, 20 conceptual, 15 cross-paper comparison, and 10 unanswerable. Every answerable question has a gold page and an evidence quote.

**Metrics**
- **Retrieval:** Recall/Hit/nDCG@k and MRR@8.
- **Answers:** faithfulness, relevance, correctness and refusal accuracy, graded by a local `qwen3:8b` judge.
- **Citations:** citation accuracy, checked by a script.
- **Cost:** latency and tokens.

**Significance:** each improvement is tested with a paired bootstrap (95% CI) plus a McNemar or Wilcoxon test.

**Shipped config vs. the original pipeline**

| Metric | Before | After | Δ |
|---|---|---|---|
| Recall@8 | 49.3% | 76.4% | **+27.1 pts** (significant) |
| MRR@8 | 32.7% | 67.7% | **+34.9 pts** (significant) |
| Right passage ranked #1 (Hit@1) | 21.4% | 57.1% | **+35.7 pts** (significant) |
| Answer correctness (judge) | 57.2% | 60.6% | +3.4 pts (not significant) |
| End-to-end latency | 20.2 s | 34.2 s | +14 s (mostly the reranker) |

![Evaluation results: per-metric change with 95% confidence intervals, and cumulative retrieval gain by step](../eval/results/improvement.png)

*Top: change in each metric from the original pipeline (E0) to the shipped config (E8). The dot is the mean change and the line is its 95% bootstrap confidence interval. Blue means a statistically significant gain; grey means not significant. Bottom: how much each adopted step added to the primary retrieval score (0.5·Recall@8 + 0.5·MRR@8).*

**What changed**
1. Cleaned PDF text: references, running headers and hyphenation are removed.
2. Embeddings switched to `bge-m3`.
3. MMR with λ = 0.7 (adopted at step E5). Once hybrid retrieval was added in E6, the fused path stopped using MMR, so it has no effect on the shipped pipeline. It only applies if you turn off both hybrid and the reranker.
4. Hybrid BM25 + dense retrieval with Reciprocal Rank Fusion.
5. `bge-reranker-base` cross-encoder reranking of the top 15 fused passages (30 until December 2026, see below).
6. A "Paper: … | Section: …" header on every chunk.

Multi-query rewriting, HyDE, paper-aware retrieval, other chunk sizes and other embedding models were also tested, but not adopted: they either didn't help or the gain wasn't worth the extra latency.

**Want faster answers?** Set `USE_RERANKER=false` in `.env`. Retrieval drops from about 10 s to about 0.1 s on CPU. Recall@8 stays at 72.9%, still a significant gain over the original, but ranking gets somewhat worse.

**Reranking 15 passages instead of 30 (December 2026).** The reranker scores each passage that hybrid search returns, so it costs time in proportion to how many it gets. We ran the retrieval benchmark with it scoring the top 15 instead of 30, back to back on the same laptop:

| Metric | 30 passages | 15 passages | Δ |
|---|---|---|---|
| Recall@8 | 76.4% | 75.7% | −0.7 pts (not significant) |
| MRR@8 | 67.8% | 67.9% | +0.2 pts (not significant) |
| Hit@1 | 57.1% | 57.1% | 0 |
| Retrieval latency | 21.6 s | 12.2 s | **−9.5 s, −44%** (significant) |

The laptop was short of memory, so both times are about twice those above. The relative saving is what counts. Two cheaper options were also tried and not adopted: `cross-encoder/ms-marco-MiniLM-L-6-v2` as the reranker (3.6 s, but Recall@8 fell to 69.3%), and no reranker (0.4 s, but Hit@1 fell to 47.1%). The shipped config now uses 15.

<details>
<summary><b>More comparison charts</b> (retrieval only, 70 answerable questions)</summary>

Every chart shows the change in each metric, with the 95% bootstrap confidence interval as a line. Blue marks a statistically significant gain and grey marks a change that is not significant.

**Shipped config (E8) vs. the original pipeline (E0): retrieval metrics**

Each of E8's retrieval gains is significant.

![E8 vs E0 retrieval](../eval/results/retrieval_E8_vs_E0.png)

**The faster option: E8 without the reranker vs. the original**

Recall@8 goes from 49.3 to 72.9 and MRR@8 from 32.7 to 56.9, both significant. Retrieval latency stays at about 0.1 s.

![E8_norerank vs E0](../eval/results/retrieval_E8_norerank_vs_E0.png)

**What the reranker adds on top of everything else (E8 vs. E8 without the reranker)**

Ranking improves: MRR@8 +10.8 pts (p = 0.053) and nDCG@8 +8.0 pts (p = 0.026, significant). Recall barely changes (+3.6 pts, not significant), and retrieval costs about 10 s more per query.

![E8 vs E8_norerank](../eval/results/retrieval_E8_vs_E8_norerank.png)

**The reranker added before chunk headers existed (E7 vs. E6)**

On its own it gave a smaller and not significant gain: MRR@8 +5.2 pts (p = 0.16).

![E7 vs E6](../eval/results/retrieval_E7_vs_E6.png)

**Why multi-query rewriting was not shipped (E9a vs. E8)**

Recall@8 +1.4 pts and Hit@1 unchanged, neither significant. Retrieval goes from 10 s to 25 s.

![E9a vs E8](../eval/results/retrieval_E9a_vs_E8.png)

**Best retrieval score overall: E9a vs. the original**

E9a scores slightly higher than E8 but costs too much latency.

![E9a vs E0](../eval/results/retrieval_E9a_vs_E0.png)

</details>

**Reports:** [`eval/results/improvement_report.md`](../eval/results/improvement_report.md), [`eval/results/improvement.png`](../eval/results/improvement.png), [`eval/results/summary.md`](../eval/results/summary.md).

**Reproduce**

```bash
pip install -r requirements.txt
ollama pull qwen3:8b
python -m eval.download_papers
python -m eval.run_experiments --stage retrieval   # greedy sweep (fast)
python -m eval.run_experiments --stage full --configs E0 E8   # generation + LLM judge (slow)
python -m eval.compare --baseline E0 --candidate E8
```
