# RAG experiment summary

## Retrieval sweep (greedy forward selection)

Primary score = 0.5·Recall@8 + 0.5·MRR@8; a variant is adopted only if it beats the current best by ≥ 0.005. All values in %.

| Step | Config | Change | Primary | Recall@8 | MRR@8 | nDCG@8 | Hit@1 | Paper cov.@8 | Latency (s) | Adopted |
|---|---|---|---|---|---|---|---|---|---|---|
| E0 | E0 | — | 41.0 | 49.3 | 32.7 | 35.2 | 21.4 | 100.0 | 0.08 | ✅ |
| E1 | E1 | clean_text=True | 48.2 | 55.0 | 41.5 | 41.5 | 31.4 | 99.3 | 0.04 | ✅ |
| E2 | E2 | embed_prefixes=True | 48.2 | 53.6 | 42.9 | 42.1 | 35.7 | 99.3 | 0.08 |  |
| E3 | E3a | chunk_size=400, chunk_overlap=80 | 37.9 | 45.0 | 30.8 | 32.7 | 21.4 | 99.3 | 0.04 |  |
| E3 | E3b | chunk_size=800, chunk_overlap=120 | 47.3 | 54.3 | 40.3 | 41.2 | 31.4 | 99.3 | 0.04 |  |
| E3 | E3c | chunk_size=1500, chunk_overlap=200 | 44.2 | 52.9 | 35.6 | 36.5 | 22.9 | 99.3 | 0.04 |  |
| E4 | E4a | embedding_model=mxbai-embed-large | 45.8 | 52.1 | 39.5 | 39.8 | 31.4 | 98.6 | 0.05 |  |
| E4 | E4b | embedding_model=bge-m3 | 53.3 | 63.6 | 43.0 | 45.4 | 31.4 | 100.0 | 0.05 | ✅ |
| E5 | E5a | search_type=similarity | 57.0 | 67.9 | 46.2 | 49.0 | 31.4 | 99.3 | 0.04 |  |
| E5 | E5b | search_type=mmr, mmr_lambda=0.7 | 58.4 | 68.6 | 48.2 | 50.7 | 31.4 | 100.0 | 0.05 | ✅ |
| E6 | E6 | hybrid=True | 63.3 | 70.0 | 56.6 | 56.6 | 44.3 | 100.0 | 0.05 | ✅ |
| E7 | E7 | rerank=True | 66.3 | 70.7 | 61.8 | 60.4 | 50.0 | 99.3 | 10.22 | ✅ |
| E8 | E8 | contextual_headers=True | 72.0 | 76.4 | 67.7 | 65.7 | 57.1 | 98.6 | 10.25 | ✅ |
| E9 | E9a | query_transform=multi_query | 73.1 | 77.9 | 68.4 | 66.5 | 57.1 | 98.6 | 25.04 | ✅ |
| E9 | E9b | query_transform=hyde | 71.6 | 76.4 | 66.8 | 65.3 | 55.7 | 97.9 | 27.91 |  |
| E10 | E10 | paper_aware=True | 73.1 | 77.9 | 68.4 | 66.5 | 57.1 | 98.6 | 22.74 |  |

**Final retrieval config:** `E9a`

```json
{
  "chunk_size": 1000,
  "chunk_overlap": 150,
  "clean_text": true,
  "embedding_model": "bge-m3",
  "embed_prefixes": false,
  "contextual_headers": true,
  "search_type": "mmr",
  "mmr_lambda": 0.7,
  "top_k": 8,
  "fetch_k": 20,
  "hybrid": true,
  "rerank": true,
  "rerank_model": "BAAI/bge-reranker-base",
  "rerank_fetch": 30,
  "query_transform": "multi_query",
  "paper_aware": false,
  "prompt_style": "baseline"
}
```

## End-to-end (generation + LLM judge)

Judge: `qwen3:8b`; generator: `llama3.2`. Values in % except latency.

| Config | Recall@8 | Faithfulness | Answer relevance | Answer correctness | Citation acc. | Refusal acc. (unanswerable) | False refusals | Latency (s) | Prompt tokens |
|---|---|---|---|---|---|---|---|---|---|
| E0 | 49.3 | 99.4 | 97.8 | 57.2 | 95.6 | 60.0 | 1.4 | 20.2 | 2342 |
| E8 | 76.4 | 97.4 | 99.4 | 60.6 | 88.8 | 70.0 | 0.0 | 34.2 | 2160 |
| E8_cited | 76.4 | – | – | – | 96.0 | – | – | 20.8 | 2303 |
| E9a | 77.9 | 98.9 | 100.0 | 65.9 | 84.6 | 80.0 | 0.0 | 43.0 | 2292 |

> **Judge coverage:** E0 and E8 were fully judged (E8: 79/80; one judge call failed). During E9a's judging, Ollama stopped responding: 38 of its 80 questions have no judge scores, and its row covers only the questions that were scored. E8_cited was not judged at all. Only its citation metrics, which a script checks without the judge, are reported. Treat the E9a and E8_cited rows as indicative only.

## Shipped configuration: `E8`

The app (`utils/config.py`) now runs **E8**. E9a (multi-query) was picked by the greedy sweep, but it is not shipped:

- Its retrieval gain over E8 is small and not significant (Recall@8 +1.4 pts, p = 0.64).
- It adds an extra LLM call per query (retrieval latency ~10 s → ~25 s), which is too slow for a voice assistant.

E8 vs the original app (E0), on the 80-question test set:

| Metric | E0 | E8 | Δ | Significant? |
|---|---|---|---|---|
| Recall@8 | 49.3 | 76.4 | +27.1 | ✅ p = 5e-5 |
| MRR@8 | 32.7 | 67.7 | +34.9 | ✅ p = 2e-7 |
| Hit@1 | 21.4 | 57.1 | +35.7 | ✅ p = 4e-7 |
| Answer correctness | 57.2 | 60.6 | +3.4 | n.s. |
| Faithfulness | 99.4 | 97.4 | −2.0 | n.s. |
| Refusal acc. (unanswerable) | 60.0 | 70.0 | +10.0 | n.s. (n = 10) |
| End-to-end latency (s) | 20.2 | 34.2 | +14.0 | ⚠️ slower (reranker) |

Full details are in `improvement_report.md` and `improvement.png`. The reranker accounts for ~10 s of the added latency. Setting `USE_RERANKER = False` gives the `E8_norerank` variant (Recall@8 72.9, MRR@8 56.9, retrieval latency ~0.1 s). That is still a significant gain over E0, at the cost of somewhat worse ranking.
