# Improvement report: `E8` vs `E0`

Stage: **full** · questions: 80 · paired bootstrap with 1000 resamples · McNemar exact test for hit/miss metrics, Wilcoxon signed-rank for graded ones. "Significant" = 95% CI excludes 0 **and** p < 0.05.

## Headline

- **Recall@8**: 49.3% → 76.4% (**+27.1 pts** (+55% relative); 95% CI +17.8 … +37.9; p = 5.17e-05) ✅ better
- **MRR@8**: 32.7% → 67.7% (**+34.9 pts** (+107% relative); 95% CI +25.2 … +44.3; p = 1.56e-07) ✅ better
- **Faithfulness**: 99.4% → 97.4% (**-2.0 pts** (-2% relative); 95% CI -5.3 … +0.4; p = 0.653) ≈ not significant
- **Answer correctness**: 57.2% → 60.6% (**+3.4 pts** (+6% relative); 95% CI -3.8 … +10.3; p = 0.47) ≈ not significant
- **Refusal accuracy (unanswerable)**: 60.0% → 70.0% (**+10.0 pts** (+17% relative); 95% CI -20.0 … +40.0; p = 1) ≈ not significant

## All quality metrics

| Metric | n | Baseline | Candidate | Δ (pts) | Relative | 95% CI of Δ | p | Test | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Recall@8 | 70 | 49.3 | 76.4 | +27.1 | +55.1% | [+17.8, +37.9] | 5.17e-05 | Wilcoxon signed-rank | ✅ better |
| MRR@8 | 70 | 32.7 | 67.7 | +34.9 | +106.8% | [+25.2, +44.3] | 1.56e-07 | Wilcoxon signed-rank | ✅ better |
| nDCG@8 | 70 | 35.2 | 65.7 | +30.6 | +86.9% | [+22.8, +38.6] | 9.91e-08 | Wilcoxon signed-rank | ✅ better |
| Hit@8 | 70 | 60.0 | 88.6 | +28.6 | +47.6% | [+17.1, +40.0] | 1.1e-05 | McNemar (exact) | ✅ better |
| Hit@1 | 70 | 21.4 | 57.1 | +35.7 | +166.7% | [+24.3, +47.1] | 4.17e-07 | McNemar (exact) | ✅ better |
| Recall@5 | 70 | 43.6 | 70.7 | +27.1 | +62.3% | [+17.1, +38.6] | 8.12e-05 | Wilcoxon signed-rank | ✅ better |
| Precision@8 (page) | 70 | 15.2 | 24.6 | +9.5 | +62.4% | [+5.9, +13.0] | 2.08e-05 | Wilcoxon signed-rank | ✅ better |
| Paper coverage@8 | 70 | 100.0 | 98.6 | -1.4 | -1.4% | [-3.6, +0.0] | 0.644 | Wilcoxon signed-rank | ≈ not significant |
| Faithfulness | 69 | 99.4 | 97.4 | -2.0 | -2.0% | [-5.3, +0.4] | 0.653 | Wilcoxon signed-rank | ≈ not significant |
| Answer correctness | 80 | 57.2 | 60.6 | +3.4 | +6.0% | [-3.8, +10.3] | 0.47 | Wilcoxon signed-rank | ≈ not significant |
| Answer relevance | 80 | 97.8 | 99.4 | +1.6 | +1.6% | [-0.9, +4.4] | 0.532 | Wilcoxon signed-rank | ≈ not significant |
| Citation accuracy | 23 | 94.4 | 95.1 | +0.7 | +0.7% | [-9.2, +9.4] | 0.741 | Wilcoxon signed-rank | ≈ not significant |
| Answers with citations | 80 | 36.2 | 46.2 | +10.0 | +27.6% | [+0.0, +20.0] | 0.115 | McNemar (exact) | ≈ not significant |
| Refusal accuracy (unanswerable) | 10 | 60.0 | 70.0 | +10.0 | +16.7% | [-20.0, +40.0] | 1 | McNemar (exact) | ≈ not significant |
| False refusals (answerable) | 70 | 1.4 | 0.0 | -1.4 | -100.0% | [-4.3, +0.0] | 1 | McNemar (exact) | ≈ not significant |

## Cost and latency

Latencies replay the original (uncached) timing of every LLM call; measured on a laptop (i5-12500H, RTX 3050 4 GB).

| Metric | Baseline | Candidate | Δ | Relative | 95% CI of Δ | Verdict |
|---|---|---|---|---|---|---|
| Retrieval latency (s) | 2.10 | 14.23 | +12.12 | +576.4% | [+11.00, +13.79] | ⚠️ worse |
| Generation latency (s) | 18.09 | 19.97 | +1.88 | +10.4% | [-0.75, +5.15] | ≈ not significant |
| End-to-end latency (s) | 20.20 | 34.20 | +14.00 | +69.3% | [+11.07, +17.69] | ⚠️ worse |
| Prompt tokens / query | 2341.65 | 2160.45 | -181.20 | -7.7% | [-248.21, -110.89] | ✅ better |
| Output tokens / query | 378.44 | 431.98 | +53.54 | +14.1% | [-5.81, +123.82] | ≈ not significant |

## By question type

| Type | n | Recall@8 (base → cand) | MRR@8 (base → cand) | Paper coverage@8 (base → cand) | Faithfulness (base → cand) | Answer correctness (base → cand) | Refusal accuracy (unanswerable) (base → cand) |
|---|---|---|---|---|---|---|---|
| comparison | 15 | 30.0 → 40.0 (+10.0) | 15.1 → 36.8 (+21.7) | 100.0 → 93.3 (-6.7) | 99.3 → 100.0 (+0.7) | 50.0 → 48.3 (-1.7) | – |
| conceptual | 20 | 45.0 → 62.5 (+17.5) | 33.7 → 61.7 (+28.0) | 100.0 → 100.0 (+0.0) | 100.0 → 97.0 (-3.0) | 51.2 → 50.0 (-1.2) | – |
| factual | 35 | 60.0 → 100.0 (+40.0) | 39.7 → 84.3 (+44.6) | 100.0 → 100.0 (+0.0) | 99.0 → 96.5 (-2.5) | 62.9 → 69.3 (+6.4) | – |
| unanswerable | 10 | – | – | – | – | 60.0 → 70.0 (+10.0) | 60.0 → 70.0 (+10.0) |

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

## Per-question changes (Hit@8)

- **Fixed** (miss → hit): 21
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

![improvement chart](improvement.png)
