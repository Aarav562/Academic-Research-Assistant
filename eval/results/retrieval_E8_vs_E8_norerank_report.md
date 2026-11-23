# Improvement report: `E8` vs `E8_norerank`

Stage: **retrieval** · questions: 80 · paired bootstrap with 1000 resamples · McNemar exact test for hit/miss metrics, Wilcoxon signed-rank for graded ones. "Significant" = 95% CI excludes 0 **and** p < 0.05.

## Headline

- **Recall@8**: 72.9% → 76.4% (**+3.6 pts** (+5% relative); 95% CI +0.0 … +7.9; p = 0.291) ≈ not significant
- **MRR@8**: 56.9% → 67.7% (**+10.8 pts** (+19% relative); 95% CI +3.4 … +19.1; p = 0.053) ≈ not significant

## All quality metrics

| Metric | n | Baseline | Candidate | Δ (pts) | Relative | 95% CI of Δ | p | Test | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Recall@8 | 70 | 72.9 | 76.4 | +3.6 | +4.9% | [+0.0, +7.9] | 0.291 | Wilcoxon signed-rank | ≈ not significant |
| MRR@8 | 70 | 56.9 | 67.7 | +10.8 | +19.0% | [+3.4, +19.1] | 0.053 | Wilcoxon signed-rank | ≈ not significant |
| nDCG@8 | 70 | 57.8 | 65.7 | +8.0 | +13.8% | [+3.0, +13.4] | 0.0258 | Wilcoxon signed-rank | ✅ better |
| Hit@8 | 70 | 85.7 | 88.6 | +2.9 | +3.3% | [-2.9, +10.0] | 0.688 | McNemar (exact) | ≈ not significant |
| Hit@1 | 70 | 45.7 | 57.1 | +11.4 | +25.0% | [+1.4, +22.9] | 0.0768 | McNemar (exact) | ≈ not significant |
| Recall@5 | 70 | 66.4 | 70.7 | +4.3 | +6.5% | [-1.4, +10.0] | 0.218 | Wilcoxon signed-rank | ≈ not significant |
| Precision@8 (page) | 70 | 25.0 | 24.6 | -0.4 | -1.4% | [-2.7, +1.6] | 0.837 | Wilcoxon signed-rank | ≈ not significant |
| Paper coverage@8 | 70 | 98.6 | 98.6 | +0.0 | +0.0% | [-2.1, +2.1] | 1 | Wilcoxon signed-rank | ≈ not significant |

## Cost and latency

Latencies replay the original (uncached) timing of every LLM call; measured on a laptop (i5-12500H, RTX 3050 4 GB).

| Metric | Baseline | Candidate | Δ | Relative | 95% CI of Δ | Verdict |
|---|---|---|---|---|---|---|
| Retrieval latency (s) | 0.09 | 10.25 | +10.15 | +11142.8% | [+9.45, +10.80] | ⚠️ worse |

## By question type

| Type | n | Recall@8 (base → cand) | MRR@8 (base → cand) | Paper coverage@8 (base → cand) |
|---|---|---|---|---|
| comparison | 15 | 36.7 → 40.0 (+3.3) | 18.5 → 36.8 (+18.3) | 93.3 → 93.3 (+0.0) |
| conceptual | 20 | 52.5 → 62.5 (+10.0) | 53.4 → 61.7 (+8.3) | 100.0 → 100.0 (+0.0) |
| factual | 35 | 100.0 → 100.0 (+0.0) | 75.3 → 84.3 (+9.0) | 100.0 → 100.0 (+0.0) |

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

- **Fixed** (miss → hit): 4
- **Regressed** (hit → miss): 2

**Fixed examples:**
- `q052` (conceptual) How does BERT's approach to pre-training differ from previous methods, and what advantage does this provide?
- `q060` (comparison) How do DPR and SentenceBERT differ in their approaches to training sentence encoders?
- `q061` (comparison) How do ReAct and SentenceBERT differ in their approach to training and evaluation?
- `q064` (comparison) How do BERT and ReAct differ in their approach to using language models for tasks beyond simple text generation?

**Regressions:**
- `q058` (comparison) How do RAG and SentenceBERT differ in their approach to fine-tuning pre-trained models for NLP tasks?
- `q062` (comparison) How do LoRA and RAG differ in their approach to improving the performance of pre-trained language models?

![improvement chart](retrieval_E8_vs_E8_norerank.png)
