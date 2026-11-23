# Improvement report: `E9a` vs `E8`

Stage: **retrieval** · questions: 80 · paired bootstrap with 1000 resamples · McNemar exact test for hit/miss metrics, Wilcoxon signed-rank for graded ones. "Significant" = 95% CI excludes 0 **and** p < 0.05.

## Headline

- **Recall@8**: 76.4% → 77.9% (**+1.4 pts** (+2% relative); 95% CI +0.0 … +3.6; p = 0.644) ≈ not significant
- **MRR@8**: 67.7% → 68.4% (**+0.7 pts** (+1% relative); 95% CI +0.2 … +1.3; p = 0.13) ≈ not significant

## All quality metrics

| Metric | n | Baseline | Candidate | Δ (pts) | Relative | 95% CI of Δ | p | Test | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Recall@8 | 70 | 76.4 | 77.9 | +1.4 | +1.9% | [+0.0, +3.6] | 0.644 | Wilcoxon signed-rank | ≈ not significant |
| MRR@8 | 70 | 67.7 | 68.4 | +0.7 | +1.0% | [+0.2, +1.3] | 0.13 | Wilcoxon signed-rank | ≈ not significant |
| nDCG@8 | 70 | 65.7 | 66.5 | +0.8 | +1.1% | [+0.1, +1.6] | 0.13 | Wilcoxon signed-rank | ≈ not significant |
| Hit@8 | 70 | 88.6 | 91.4 | +2.9 | +3.2% | [+0.0, +7.1] | 0.5 | McNemar (exact) | ≈ not significant |
| Hit@1 | 70 | 57.1 | 57.1 | +0.0 | +0.0% | [+0.0, +0.0] | 1 | McNemar (exact) | ≈ not significant |
| Recall@5 | 70 | 70.7 | 70.7 | +0.0 | +0.0% | [+0.0, +0.0] | 1 | Wilcoxon signed-rank | ≈ not significant |
| Precision@8 (page) | 70 | 24.6 | 25.4 | +0.7 | +2.9% | [-0.2, +1.6] | 0.393 | Wilcoxon signed-rank | ≈ not significant |
| Paper coverage@8 | 70 | 98.6 | 98.6 | +0.0 | +0.0% | [+0.0, +0.0] | 1 | Wilcoxon signed-rank | ≈ not significant |

## Cost and latency

Latencies replay the original (uncached) timing of every LLM call; measured on a laptop (i5-12500H, RTX 3050 4 GB).

| Metric | Baseline | Candidate | Δ | Relative | 95% CI of Δ | Verdict |
|---|---|---|---|---|---|---|
| Retrieval latency (s) | 10.25 | 25.04 | +14.80 | +144.5% | [+13.85, +15.68] | ⚠️ worse |

## By question type

| Type | n | Recall@8 (base → cand) | MRR@8 (base → cand) | Paper coverage@8 (base → cand) |
|---|---|---|---|---|
| comparison | 15 | 40.0 → 40.0 (+0.0) | 36.8 → 37.8 (+1.0) | 93.3 → 93.3 (+0.0) |
| conceptual | 20 | 62.5 → 67.5 (+5.0) | 61.7 → 63.4 (+1.7) | 100.0 → 100.0 (+0.0) |
| factual | 35 | 100.0 → 100.0 (+0.0) | 84.3 → 84.3 (+0.0) | 100.0 → 100.0 (+0.0) |

## Contribution of each adopted step (retrieval sweep)

| Step | Config | Change | Primary | Δ primary | Recall@8 | MRR@8 | nDCG@8 |
|---|---|---|---|---|---|---|---|
| E0 Baseline (original app) | E0 | baseline | 41.0 | – | 49.3 | 32.7 | 35.2 |
| E1 Text cleaning | E1 | clean_text=True | 48.2 | +7.3 | 55.0 | 41.5 | 41.5 |
| E4 Embedding model | E4b | embedding_model=bge-m3 | 53.3 | +5.1 | 63.6 | 43.0 | 45.4 |
| E5 Search type | E5b | search_type=mmr, mmr_lambda=0.7 | 58.4 | +5.1 | 68.6 | 48.2 | 50.7 |
| E6 Hybrid BM25 + dense (RRF) | E6 | hybrid=True | 63.3 | +4.9 | 70.0 | 56.6 | 56.6 |
| E7 Cross-encoder reranking | E7 | rerank=True | 66.3 | +3.0 | 70.7 | 61.8 | 60.4 |
| E8 Contextual chunk headers | E8 | contextual_headers=True | 72.0 | +5.8 | 76.4 | 67.7 | 65.7 |
| E9 Query transformation | E9a | query_transform=multi_query | 73.1 | +1.1 | 77.9 | 68.4 | 66.5 |

## Per-question changes (Hit@8)

- **Fixed** (miss → hit): 2
- **Regressed** (hit → miss): 0

**Fixed examples:**
- `q036` (conceptual) Why does the BERT model perform better on some GLUE tasks compared to others?
- `q045` (conceptual) How does ColBERT achieve a balance between effectiveness and efficiency in passage retrieval, and what are the implications of its performance compared to other models?

![improvement chart](retrieval_E9a_vs_E8.png)
