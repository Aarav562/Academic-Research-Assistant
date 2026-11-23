# Improvement report: `E9a` vs `E0`

Stage: **retrieval** · questions: 80 · paired bootstrap with 1000 resamples · McNemar exact test for hit/miss metrics, Wilcoxon signed-rank for graded ones. "Significant" = 95% CI excludes 0 **and** p < 0.05.

## Headline

- **Recall@8**: 49.3% → 77.9% (**+28.6 pts** (+58% relative); 95% CI +19.3 … +39.3; p = 1.7e-05) ✅ better
- **MRR@8**: 32.7% → 68.4% (**+35.7 pts** (+109% relative); 95% CI +26.2 … +45.0; p = 3.51e-08) ✅ better

## All quality metrics

| Metric | n | Baseline | Candidate | Δ (pts) | Relative | 95% CI of Δ | p | Test | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Recall@8 | 70 | 49.3 | 77.9 | +28.6 | +58.0% | [+19.3, +39.3] | 1.7e-05 | Wilcoxon signed-rank | ✅ better |
| MRR@8 | 70 | 32.7 | 68.4 | +35.7 | +109.0% | [+26.2, +45.0] | 3.51e-08 | Wilcoxon signed-rank | ✅ better |
| nDCG@8 | 70 | 35.2 | 66.5 | +31.3 | +89.1% | [+23.6, +39.3] | 2.38e-08 | Wilcoxon signed-rank | ✅ better |
| Hit@8 | 70 | 60.0 | 91.4 | +31.4 | +52.4% | [+21.4, +42.9] | 2.98e-06 | McNemar (exact) | ✅ better |
| Hit@1 | 70 | 21.4 | 57.1 | +35.7 | +166.7% | [+24.3, +47.1] | 4.17e-07 | McNemar (exact) | ✅ better |
| Recall@5 | 70 | 43.6 | 70.7 | +27.1 | +62.3% | [+17.1, +38.6] | 8.12e-05 | Wilcoxon signed-rank | ✅ better |
| Precision@8 (page) | 70 | 15.2 | 25.4 | +10.2 | +67.1% | [+6.4, +13.9] | 7.66e-06 | Wilcoxon signed-rank | ✅ better |
| Paper coverage@8 | 70 | 100.0 | 98.6 | -1.4 | -1.4% | [-3.6, +0.0] | 0.644 | Wilcoxon signed-rank | ≈ not significant |

## Cost and latency

Latencies replay the original (uncached) timing of every LLM call; measured on a laptop (i5-12500H, RTX 3050 4 GB).

| Metric | Baseline | Candidate | Δ | Relative | 95% CI of Δ | Verdict |
|---|---|---|---|---|---|---|
| Retrieval latency (s) | 0.08 | 25.04 | +24.96 | +29927.4% | [+24.28, +25.62] | ⚠️ worse |

## By question type

| Type | n | Recall@8 (base → cand) | MRR@8 (base → cand) | Paper coverage@8 (base → cand) |
|---|---|---|---|---|
| comparison | 15 | 30.0 → 40.0 (+10.0) | 15.1 → 37.8 (+22.7) | 100.0 → 93.3 (-6.7) |
| conceptual | 20 | 45.0 → 67.5 (+22.5) | 33.7 → 63.4 (+29.7) | 100.0 → 100.0 (+0.0) |
| factual | 35 | 60.0 → 100.0 (+40.0) | 39.7 → 84.3 (+44.6) | 100.0 → 100.0 (+0.0) |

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

- **Fixed** (miss → hit): 23
- **Regressed** (hit → miss): 1

**Fixed examples:**
- `q001` (factual) In the BERT paper, what is the average performance score across all tasks for the BERTLARGE model according to the GLUE benchmark?
- `q002` (factual) What is the formula used to compute the probability of a word being the start of the answer span in BERT?
- `q003` (factual) What percentage of the time is the [MASK] token used during the training of the BERT model?
- `q004` (factual) How long does it take to replicate BERT's results using a single Cloud TPU?
- `q005` (factual) What is the main difference between BERT and the models proposed by Peters et al. (2018a) and Radford et al. (2018)?
- `q010` (factual) How does ColBERT compute the relevance score between a query and a document?
- `q012` (factual) What is the main advantage of the ColBERT model over previous ranking models based on deep language models?
- `q014` (factual) In the DPR paper, what is the Top-5 accuracy improvement of the Dense Passage Retriever compared to BM25?

**Regressions:**
- `q068` (comparison) How do ColBERT and LoRA address the trade-off between model efficiency and performance in their respective approaches?

![improvement chart](retrieval_E9a_vs_E0.png)
