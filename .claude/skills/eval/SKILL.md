---
name: eval
description: Run ARA's retrieval benchmark on the current code and compare it with the shipped config (E8), or run the workspace eval of citations, links and approaches. Use after changing anything in rag/, the retrieval settings in utils/config.py, chunking, prompts that affect citations, or when asked whether a change made answers or search better or worse.
---

# Evaluate a change

Background is in `docs/evaluation.md`. The benchmark: 8 arXiv papers, 80 questions (70 answerable, each with a gold page). The shipped config is **E8** (hybrid BM25 + dense with RRF, `bge-reranker-base`, contextual chunk headers). Baseline numbers are in `eval/results/runs/E8.json`: Recall@8 76.4%, MRR@8 67.7%, Hit@1 57.1%.

Use the project's Python (`./venv/Scripts/python.exe` on Windows, `./venv/bin/python` elsewhere).

## 1. Retrieval: the current code against E8 (minutes, needs only the embedding model)

```bash
python -m eval.download_papers                                   # once; PDFs go to eval/papers/
python -m eval.run_experiments --stage retrieval --configs SHIPPED --force
python -m eval.compare --baseline E8 --candidate SHIPPED --stage retrieval --out retrieval_SHIPPED_vs_E8
```

`SHIPPED` means the settings in `utils/config.py` with the code as it is now. `--force` matters: without it a cached run with the same settings is reused, and a code change wouldn't show. Check that the embedding server answers first (Ollama with `bge-m3` by default). The reranker runs on the CPU and takes about 10 s per question.

To try a setting without changing the app, add a variant to `STEPS` in `eval/configs.py` or change `utils/config.py` temporarily, then run it the same way.

## 2. Answers: generation plus an LLM judge (slow; needs `qwen3:8b` in Ollama)

```bash
python -m eval.run_experiments --stage full --configs E8 SHIPPED
python -m eval.compare --baseline E8 --candidate SHIPPED --stage full --out full_SHIPPED_vs_E8
```

If `qwen3:8b` isn't pulled (`ollama list`), say so and stop. Don't pull a model without asking: it is about 5 GB.

## 3. Workspace: citations, links and approaches (the app must be running)

```bash
python -m eval.workspace_eval chat
python -m eval.workspace_eval links --label <RESEARCH_MODEL>
python -m eval.workspace_eval approaches --label <RESEARCH_MODEL>
```

These write `eval/results/workspace/to_judge.json`. Judge each item yourself as `docs/evaluation.md` describes, write `judgments.json`, then run `python -m eval.workspace_eval report`.

## Report

Read the `_report.md` that `compare` writes and give the user:
- each metric before and after, the change, and whether it is significant (paired bootstrap CI, McNemar/Wilcoxon);
- the retrieval latency change;
- a verdict: is the change better, worse, or no different from E8? "Not significant" is not "better".

Don't commit new files in `eval/results/` unless the user asks. Outputs from runs that weren't adopted are noise.
