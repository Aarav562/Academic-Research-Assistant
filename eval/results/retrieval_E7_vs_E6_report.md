# Improvement report: `E7` vs `E6`

Stage: **retrieval** · questions: 80 · paired bootstrap with 1000 resamples · McNemar exact test for hit/miss metrics, Wilcoxon signed-rank for graded ones. "Significant" = 95% CI excludes 0 **and** p < 0.05.

## Headline

- **Recall@8**: 70.0% → 70.7% (**+0.7 pts** (+1% relative); 95% CI -1.4 … +3.6; p = 0.82) ≈ not significant
- **MRR@8**: 56.6% → 61.8% (**+5.2 pts** (+9% relative); 95% CI -1.8 … +12.4; p = 0.158) ≈ not significant

## All quality metrics

| Metric | n | Baseline | Candidate | Δ (pts) | Relative | 95% CI of Δ | p | Test | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Recall@8 | 70 | 70.0 | 70.7 | +0.7 | +1.0% | [-1.4, +3.6] | 0.82 | Wilcoxon signed-rank | ≈ not significant |
| MRR@8 | 70 | 56.6 | 61.8 | +5.2 | +9.3% | [-1.8, +12.4] | 0.158 | Wilcoxon signed-rank | ≈ not significant |
| nDCG@8 | 70 | 56.6 | 60.4 | +3.8 | +6.7% | [-0.9, +8.8] | 0.0964 | Wilcoxon signed-rank | ≈ not significant |
| Hit@8 | 70 | 82.9 | 84.3 | +1.4 | +1.7% | [-2.9, +7.1] | 1 | McNemar (exact) | ≈ not significant |
| Hit@1 | 70 | 44.3 | 50.0 | +5.7 | +12.9% | [-4.3, +15.7] | 0.424 | McNemar (exact) | ≈ not significant |
| Recall@5 | 70 | 65.7 | 69.3 | +3.6 | +5.4% | [-1.4, +9.3] | 0.399 | Wilcoxon signed-rank | ≈ not significant |
| Precision@8 (page) | 70 | 23.2 | 21.8 | -1.4 | -6.2% | [-3.4, +0.5] | 0.268 | Wilcoxon signed-rank | ≈ not significant |
| Paper coverage@8 | 70 | 100.0 | 99.3 | -0.7 | -0.7% | [-2.1, +0.0] | 0.815 | Wilcoxon signed-rank | ≈ not significant |

## Cost and latency

Latencies replay the original (uncached) timing of every LLM call; measured on a laptop (i5-12500H, RTX 3050 4 GB).

| Metric | Baseline | Candidate | Δ | Relative | 95% CI of Δ | Verdict |
|---|---|---|---|---|---|---|
| Retrieval latency (s) | 0.05 | 10.22 | +10.16 | +18843.3% | [+9.07, +11.63] | ⚠️ worse |

## By question type

| Type | n | Recall@8 (base → cand) | MRR@8 (base → cand) | Paper coverage@8 (base → cand) |
|---|---|---|---|---|
| comparison | 15 | 23.3 → 26.7 (+3.3) | 16.6 → 20.5 (+3.9) | 100.0 → 96.7 (-3.3) |
| conceptual | 20 | 52.5 → 52.5 (+0.0) | 53.5 → 60.3 (+6.8) | 100.0 → 100.0 (+0.0) |
| factual | 35 | 100.0 → 100.0 (+0.0) | 75.4 → 80.3 (+4.9) | 100.0 → 100.0 (+0.0) |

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
- **Regressed** (hit → miss): 1

**Fixed examples:**
- `q061` (comparison) How do ReAct and SentenceBERT differ in their approach to training and evaluation?
- `q064` (comparison) How do BERT and ReAct differ in their approach to using language models for tasks beyond simple text generation?

**Regressions:**
- `q070` (comparison) How do ColBERT and DPR differ in their approach to evaluating passage retrieval systems?

![improvement chart](retrieval_E7_vs_E6.png)
