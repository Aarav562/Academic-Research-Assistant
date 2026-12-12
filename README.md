# ARA, a workspace for reading research papers

Upload papers, ask questions about them, and check every answer against the cited page. Write notes while you read, connect them, and ask for research approaches that build on them.

- **Chat** answers from the papers you choose. Each citation opens the PDF at the page, with the cited lines marked. If the papers don't answer a question, ARA says so.
- **Papers** shows what is indexed, what failed and why.
- **Notes** keep the answers and passages they came from.
- **Graph** connects notes, for example "addresses a limitation in" or "uses the same dataset as". ARA suggests links with a reason, and you accept, edit or dismiss them. From selected notes it suggests research approaches. Their facts cite a page or are marked as having no passage in your papers.
- **Voice**: ask by speaking, and have answers read aloud.

Every account has its own papers, chats and notes.

## How it is built

| Part | Where |
|---|---|
| Web app (React, TypeScript) | `frontend/` |
| API (FastAPI), which also serves the built web app | `api/` |
| Database schema (Postgres, Alembic) | `api/models.py`, `migrations/` |
| Question answering (LangGraph), suggested links and approaches | `agents/` |
| PDF processing and search (Chroma, BM25, reranker) | `rag/` |
| Speech | `voice/` |
| Model server and other settings | `utils/`, `.env` |
| Benchmarks | `eval/` |

Postgres holds accounts, papers, chats, notes, citations and links. The data folder holds the PDFs and the Chroma index. Indexing and answering run in background threads of the API, so **run exactly one API process**.

A citation is never taken from the model as is. The model can only refer to passages the search returned, and the server turns these references into a paper, a page and an excerpt. For research approaches the model also has to quote the sentence it relies on, and the server compares that quote with the passage.

## Run it on your computer

You need Python 3.12, Node.js 24, Postgres (tested with 17 and 19), and [Ollama](https://ollama.com/download).

```bash
git clone https://github.com/Aarav562/Academic-Voice-Research-Assistant.git
cd Academic-Voice-Research-Assistant

python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt -c constraints.txt

ollama pull llama3.2
ollama pull bge-m3

createdb ara
cp .env.example .env              # then fill in DATABASE_URL
alembic upgrade head

cd frontend
npm ci
npm run build
cd ..
uvicorn api.main:app
```

Open http://localhost:8000 and create an account. The first start downloads the reranker and the speech model, about 1.3 GB.

On Linux without a GPU, add `--extra-index-url https://download.pytorch.org/whl/cpu` to the `pip install` line. It saves several GB.

To work on the code, run `uvicorn api.main:app --reload` and, in `frontend/`, `npm run dev`. The development server at http://localhost:5173 passes API calls on to port 8000.

After `git pull`, repeat `pip install`, `alembic upgrade head`, `npm ci` and `npm run build`.

### Settings

`.env.example` lists all settings. The ones that matter most:

| Setting | Meaning |
|---|---|
| `DATABASE_URL` | The Postgres database. Required. |
| `LLM_PROVIDER` | `ollama`, or `openai` for any server with an OpenAI-compatible API |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Where the chat model runs. The key stays on the server. |
| `RESEARCH_MODEL` | The model for links and approaches, if it isn't `LLM_MODEL`. `llama3.2` is too weak for links; `qwen3:8b` works well but is slower ([results](#citations-links-and-research-approaches)). |
| `ARA_DATA_DIR` | Where PDFs and the index are kept |
| `USE_RERANKER` | `false` makes answers faster and saves memory, and ranks passages somewhat worse |
| `ALLOW_SIGNUP` | `false` stops new accounts |
| `VOICE_ENABLED` | `false` hides the microphone and Listen buttons |

### Coming from the Streamlit version

Upload your papers again, because the new index belongs to an account. To bring over saved ideas, open Notes, choose "Import ideas" and pick `data/research_ideas.json`.

## Checks

```bash
python -m unittest discover -s tests       # needs DATABASE_URL; uses a temporary schema in that database
cd frontend
npm test
npm run build
```

Models are replaced by stand-ins in these tests. GitHub Actions runs them on every push, and also builds the production image and starts it.

The end-to-end test uses real models. It uploads two papers, asks, opens the cited page, saves notes, accepts a suggested link, requests an approach, and checks that a second account sees none of it. Start the app first, then:

```bash
python -m eval.download_papers
cd frontend
npm run e2e                                # E2E_BASE_URL=... for another address
```

It needs Chrome and creates accounts, so don't run it against a server whose data matters.

## Deployment

### Where the models run

The chat model needs a GPU or a hosted provider. With `llama3.2` (3B), one answer took 43 seconds on a laptop CPU (Core i5-12500H) and 2.7 seconds on its 4 GB GPU, and every question needs more than one call. Embedding is different: `bge-m3` was as fast on the CPU (1.7 passages per second) as on the GPU.

So the default for production is:

- **Chat model:** a hosted provider with an OpenAI-compatible API, set with `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`. It has to support JSON schema output (`response_format`).
- **Embeddings:** `bge-m3` in Ollama, on the same server as the app.

On a server with a GPU, Ollama can run both (see below).

### One server with Docker

`docker-compose.yml` runs everything: Caddy for HTTPS, the app, Postgres, and Ollama. Plan for 4 CPU cores and 8 GB of memory. The app alone used up to 3.5 GB with the reranker and speech model loaded.

1. Point a domain at the server, and open ports 80 and 443.
2. `cp deploy/.env.example .env`, then fill in the domain, a database password and the chat model.
3. `docker compose up -d --build`. The app migrates the database at each start.
4. Check `https://your-domain/api/health`. It returns `{"status": "ok"}` when the app can reach its database.
5. Create your account, then set `ALLOW_SIGNUP=false` and run `docker compose up -d` again, unless anyone may join.

To update: `git pull`, then `docker compose up -d --build`.

With an NVIDIA GPU and the NVIDIA Container Toolkit, set the Ollama block in `.env` and start with `docker compose -f docker-compose.yml -f deploy/gpu.yml up -d --build`.

**Backups.** The volumes `database` and `papers` belong together: papers, notes and citations are in Postgres, the PDFs and the index in `papers`.

```bash
docker compose stop app
docker compose exec -T db pg_dump -U ara ara > ara.sql
docker compose cp app:/data ./ara-data
docker compose start app
```

### Other hosts

Any service that runs a container works if it offers these:

- a persistent disk, mounted at `/data`
- one instance that is always on, with 4 GB of memory
- Postgres, as `DATABASE_URL`
- HTTPS, because browsers only allow the microphone and secure cookies with it
- an embedding server: Ollama with `bge-m3`, or `EMBEDDING_PROVIDER=openai` with a provider that has it

Use `/api/health` as the health check. If you change the embedding model, the app indexes all papers again at its next start. `LINK_MIN_SIMILARITY`, which limits the pairs of notes that are compared, then needs a new value too.

### What leaves the server

| What | Where to | When |
|---|---|---|
| Questions, notes and the passages found for them | Your chat model's provider | Each question, suggested link or approach, unless the model runs in Ollama |
| The text of an answer | Microsoft's speech service | When someone listens to it |
| A search query | Tavily, or DuckDuckGo without a key | When a question needs the web |

Recordings are turned into text on the server and not kept.

## Evaluation

### Citations, links and research approaches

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

Every item with its judgment and reason is in [`eval/results/workspace/`](eval/results/workspace/report.md). To repeat it, start the app and run:

```bash
python -m eval.download_papers
python -m eval.workspace_eval chat
python -m eval.workspace_eval links --label qwen3:8b        # the label should name the app's RESEARCH_MODEL
python -m eval.workspace_eval approaches --label qwen3:8b
# judge to_judge.json in judgments.json, then:
python -m eval.workspace_eval report
```

### Retrieval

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

![Evaluation results: per-metric change with 95% confidence intervals, and cumulative retrieval gain by step](eval/results/improvement.png)

*Top: change in each metric from the original pipeline (E0) to the shipped config (E8). The dot is the mean change and the line is its 95% bootstrap confidence interval. Blue means a statistically significant gain; grey means not significant. Bottom: how much each adopted step added to the primary retrieval score (0.5·Recall@8 + 0.5·MRR@8).*

**What changed**
1. Cleaned PDF text: references, running headers and hyphenation are removed.
2. Embeddings switched to `bge-m3`.
3. MMR with λ = 0.7 (adopted at step E5). Once hybrid retrieval was added in E6, the fused path stopped using MMR, so it has no effect on the shipped pipeline. It only applies if you turn off both hybrid and the reranker.
4. Hybrid BM25 + dense retrieval with Reciprocal Rank Fusion.
5. `bge-reranker-base` cross-encoder reranking.
6. A "Paper: … | Section: …" header on every chunk.

Multi-query rewriting, HyDE, paper-aware retrieval, other chunk sizes and other embedding models were also tested, but not adopted: they either didn't help or the gain wasn't worth the extra latency.

**Want faster answers?** Set `USE_RERANKER=false` in `.env`. Retrieval drops from about 10 s to about 0.1 s on CPU. Recall@8 stays at 72.9%, still a significant gain over the original, but ranking gets somewhat worse.

<details>
<summary><b>More comparison charts</b> (retrieval only, 70 answerable questions)</summary>

Every chart shows the change in each metric, with the 95% bootstrap confidence interval as a line. Blue marks a statistically significant gain and grey marks a change that is not significant.

**Shipped config (E8) vs. the original pipeline (E0): retrieval metrics**

Each of E8's retrieval gains is significant.

![E8 vs E0 retrieval](eval/results/retrieval_E8_vs_E0.png)

**The faster option: E8 without the reranker vs. the original**

Recall@8 goes from 49.3 to 72.9 and MRR@8 from 32.7 to 56.9, both significant. Retrieval latency stays at about 0.1 s.

![E8_norerank vs E0](eval/results/retrieval_E8_norerank_vs_E0.png)

**What the reranker adds on top of everything else (E8 vs. E8 without the reranker)**

Ranking improves: MRR@8 +10.8 pts (p = 0.053) and nDCG@8 +8.0 pts (p = 0.026, significant). Recall barely changes (+3.6 pts, not significant), and retrieval costs about 10 s more per query.

![E8 vs E8_norerank](eval/results/retrieval_E8_vs_E8_norerank.png)

**The reranker added before chunk headers existed (E7 vs. E6)**

On its own it gave a smaller and not significant gain: MRR@8 +5.2 pts (p = 0.16).

![E7 vs E6](eval/results/retrieval_E7_vs_E6.png)

**Why multi-query rewriting was not shipped (E9a vs. E8)**

Recall@8 +1.4 pts and Hit@1 unchanged, neither significant. Retrieval goes from 10 s to 25 s.

![E9a vs E8](eval/results/retrieval_E9a_vs_E8.png)

**Best retrieval score overall: E9a vs. the original**

E9a scores slightly higher than E8 but costs too much latency.

![E9a vs E0](eval/results/retrieval_E9a_vs_E0.png)

</details>

**Reports:** [`eval/results/improvement_report.md`](eval/results/improvement_report.md), [`eval/results/improvement.png`](eval/results/improvement.png), [`eval/results/summary.md`](eval/results/summary.md).

**Reproduce**

```bash
pip install -r requirements.txt
ollama pull qwen3:8b
python -m eval.download_papers
python -m eval.run_experiments --stage retrieval   # greedy sweep (fast)
python -m eval.run_experiments --stage full --configs E0 E8   # generation + LLM judge (slow)
python -m eval.compare --baseline E0 --candidate E8
```

## License

This project is intended for **academic and educational purposes**.

Please refer to the repository for the applicable license and usage terms.
