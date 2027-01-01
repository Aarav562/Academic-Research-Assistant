<div align="center">

<img src="docs/images/sign-in.webp" alt="ARA's sign-in page: the name and the line 'Upload your papers, ask about them by text or voice, and check every answer on the page it came from' over a drawing of papers on a blue desk, with highlighted passages that are linked to each other, beside the sign-in form">

# ARA, the Academic Research Assistant

**Ask your papers a question. Each citation opens the PDF at the highlighted lines.**

Write notes while you read, connect them, and find out what to study next.

[![Checks](https://github.com/Aarav562/Academic-Research-Assistant/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/Aarav562/Academic-Research-Assistant/actions/workflows/checks.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-runs_locally-1b2426?logo=ollama&logoColor=white)

[Features](#features) · [How citations work](#how-citations-work) · [Quick start](#quick-start) · [Settings](#settings) · [Results](#results) · [Deployment](#deployment) · [Development](#development)

</div>

## Features

### Collect your papers

Drop in PDFs and ARA prepares them for search. It picks up the title, the year and the arXiv or DOI link, and tells you why if a file can't be read. Your library shows the first page of every paper. Ask about all of it, or pick a few papers for a question.

![The Papers page. Each paper is shown by its first page, with its title, year, page count, arXiv link and the button Ask below](docs/images/papers.webp)

### Ask, and check the source

Ask about one paper or compare several. Point at a yellow number in the answer to see the passage. Click it, and the paper opens beside the answer with the cited lines marked.

![A question about the ColBERT paper, its answer with yellow citation numbers, and the PDF beside it, opened at page 5 with the cited lines highlighted](docs/images/chat.webp)

### Write notes while you read

Save an answer or a single passage to a note without leaving the chat. The note keeps the answer and the sources you attach, so you can open the page again later. Press **Ctrl+K** (**⌘K** on a Mac) anywhere to find a paper, note or chat.

![The Notes page, with a searchable list of notes on the left. The open note on the right shows its text, the notes it is linked to and its sources](docs/images/notes.webp)

### Connect your notes

Press **Set up connections** and ARA compares your notes and links the ones that are related, for example with "addresses a limitation in" or "uses the same dataset as". Each link comes with a reason and the sources of both notes. You can edit or delete any of them, and a deleted link doesn't come back. On the map, drag the notes, zoom, and choose which kinds of links to show. `llama3.2` gets most links wrong, so set [`RESEARCH_MODEL`](#settings) to a stronger model for this.

![The map of notes with one link selected. Each kind of link has its own colour. The button Set up connections is above the map. The panel on the right shows the link's reason, the buttons Edit and Delete link, and the cited passages of both notes](docs/images/graph.webp)

Select some notes and ARA proposes **research approaches**. Each one has a question, the facts it builds on and a way to test it. A fact either cites a page or says "No passage found in your papers".

### Voice, privacy and web search

- **Voice:** ask by speaking, and have answers read aloud.
- **Privacy:** every account has its own papers, chats and notes. By default the language models run on your own computer, through Ollama. Web searches and the text of answers read aloud [still leave it](docs/deployment.md#what-leaves-the-server).
- **Web search and calculator:** ARA uses them when a question needs more than your papers, and then shows web links or the calculation instead of page citations.

## How citations work

A language model can invent a reference that looks real. In ARA it never writes one. It can only point to passages that the search found, and the server turns those into a paper, a page and an excerpt.

```mermaid
flowchart LR
    Q([Your question]) --> R{Which tool<br>fits?}
    R -->|your papers| S[Search by keyword<br>and by meaning]
    S --> T[Rerank, keep the<br>8 best passages]
    T --> M[Model answers and<br>names passages]
    M --> C[Server looks up<br>paper, page, excerpt]
    C --> P([PDF opens at<br>the cited lines])
    R -->|something else| W[Web search, calculator<br>or general knowledge]
    W --> L([Answer without<br>paper citations])
```

Research approaches get one more check: the model has to quote the sentence behind each fact, and the server compares that quote with the passage.

## Quick start

You need [Python 3.12](https://www.python.org/downloads/), [Node.js 24](https://nodejs.org/), [PostgreSQL](https://www.postgresql.org/download/) (tested with 17 and 19) and [Ollama](https://ollama.com/download).

**1. Get the code and the Python packages**

```bash
git clone https://github.com/Aarav562/Academic-Research-Assistant.git
cd Academic-Research-Assistant

python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt -c constraints.txt
```

**2. Download the models**

```bash
ollama pull llama3.2              # answers questions
ollama pull bge-m3                # searches the papers
ollama pull qwen3:8b              # recommended for links and approaches: set RESEARCH_MODEL=qwen3:8b
```

**3. Set up the database**

```bash
createdb ara
cp .env.example .env              # then fill in DATABASE_URL
alembic upgrade head
```

If you pulled `qwen3:8b`, also set `RESEARCH_MODEL=qwen3:8b` in `.env`.

**4. Build the web app and start**

```bash
cd frontend
npm ci
npm run build
cd ..
uvicorn api.main:app
```

Open **http://localhost:8000** and create an account. The first start downloads the reranker and the speech model, about 1.3 GB.

> [!TIP]
> A GPU makes a big difference. One call to `llama3.2` took 2.7 seconds on a 4 GB laptop GPU and 43 seconds on the same laptop's CPU, and every question needs more than one. Without a GPU, you can [use a hosted model](#settings) instead.

<details>
<summary><b>Linux without a GPU</b></summary>
<br>

Add `--extra-index-url https://download.pytorch.org/whl/cpu` to the `pip install` line. It saves several GB.

</details>

<details>
<summary><b>Updating to a new version</b></summary>
<br>

After `git pull`, repeat `pip install`, `alembic upgrade head`, `npm ci` and `npm run build`.

</details>

<details>
<summary><b>Coming from the old Streamlit version</b></summary>
<br>

Upload your papers again, because the new index belongs to an account. To bring over saved ideas, open Notes, choose "Import ideas" and pick `data/research_ideas.json`.

</details>

## Settings

Settings live in `.env`. These matter most, and [`.env.example`](.env.example) explains the rest.

| Setting | Meaning |
|---|---|
| `DATABASE_URL` | The Postgres database. Required. |
| `LLM_PROVIDER` | `ollama`, or `openai` for any server with an OpenAI-compatible API |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Where the chat model runs. The key stays on the server. |
| `RESEARCH_MODEL` | The model for links and approaches, if it isn't `LLM_MODEL`. Use one with 8B parameters or more. |
| `LLM_FALLBACK_MODEL` | A second model on the same server that answers when the first is rate-limited. Off when empty. |
| `DAILY_QUESTION_LIMIT` | The most questions one account can ask in a day (UTC). `0` means no limit. |
| `USE_RERANKER` | `false` makes answers faster and saves memory, and ranks passages somewhat worse |
| `ARA_DATA_DIR` | Where PDFs and the search index are kept |
| `ALLOW_SIGNUP` | `false` stops new accounts |
| `VOICE_ENABLED` | `false` hides the microphone and Listen buttons |

## Results

**Search** was tuned and measured on 8 papers and 80 test questions. Compared with the first version of the pipeline:

| | Before | After |
|---|---|---|
| Relevant passages among the top 8 (Recall@8) | 49.3% | **76.4%** |
| Right passage ranked first (Hit@1) | 21.4% | **57.1%** |

Both gains are statistically significant. The gain in answer correctness (57.2% to 60.6%) is not. Answers also take longer, 34 seconds instead of 20 on the test laptop, mostly because of the reranker. You can turn it off with `USE_RERANKER=false`.

**Citations and links** were checked on a small set. An AI model made the judgments and no person has reviewed them, so treat the numbers as a rough guide.

| | `llama3.2` (3B) | `qwen3:8b` |
|---|---|---|
| Cited claims that the passage supports | 17 of 19 | not tested |
| Links between notes that are meaningful | 1 of 8 | **5 of 6** |
| Sound research approaches | 3 of 14 | **12 of 18** |

So use a stronger `RESEARCH_MODEL` if you can wait for it: on a 4 GB GPU, a set of approaches took about 5 minutes with `qwen3:8b` and 1 minute with `llama3.2`. Starting from linked notes didn't lead to better approaches than searching the papers alone.

The [evaluation page](docs/evaluation.md) has the method, the charts, what didn't help, and the commands to repeat it all.

## Deployment

`docker-compose.yml` runs everything on one server: HTTPS, the app, Postgres and Ollama. Plan for 4 CPU cores and 8 GB of memory, plus a domain and a hosted chat model or a GPU.

```bash
cp deploy/.env.example .env       # fill in the domain, a database password and the chat model
docker compose up -d --build
```

The [deployment guide](docs/deployment.md) covers GPU servers, backups, updates, other hosts, and which data leaves the server.

## Development

Run `uvicorn api.main:app --reload`, and `npm run dev` in `frontend/`. The development server at http://localhost:5173 passes API calls on to port 8000.

| Part | Where |
|---|---|
| Web app (React, TypeScript) | `frontend/` |
| API (FastAPI), which also serves the built web app | `api/` |
| Database schema (Postgres, Alembic) | `api/models.py`, `migrations/` |
| Question answering (LangGraph), links and approaches | `agents/` |
| PDF processing and search (Chroma, BM25, reranker) | `rag/` |
| Speech | `voice/` |
| Model server and other settings | `utils/` |
| Benchmarks | `eval/` |

Postgres holds accounts, papers, chats, notes, citations and links. The data folder holds the PDFs, a picture of each first page, and the Chroma index.

> [!IMPORTANT]
> Run exactly one API process. Indexing and answering happen in its background threads.

While an answer is written, the page shows it as it comes in. The server sends the steps and the words as server-sent events (`api/live.py`), and the page swaps in the saved answer with its checked citations at the end. The draft is kept in the API process's memory, which is one more reason for a single process. If the stream drops, the page reads the chat every second until the answer is saved.

### Tests

```bash
python -m unittest discover -s tests       # needs DATABASE_URL; uses a temporary schema in that database
cd frontend
npm test
npm run build
```

These tests replace the models with stand-ins. GitHub Actions runs them on every push, then builds the production image and starts it.

`tests/test_replay.py` runs whole questions through the agent with replies a real model gave once, saved in `tests/replay/cassette.json`, so a change to a prompt or to the agent's steps shows up without a model server. A changed prompt has no saved reply, and the test says so. To record new replies with the model in `.env`:

```bash
ARA_RECORD=1 python -m unittest tests.test_replay
```

Recording keeps the replies the tests used and drops the rest. Check the new replies before committing them.

<details>
<summary><b>End-to-end test with real models</b></summary>
<br>

It uploads two papers, asks a question, opens the cited page, saves notes, connects them, requests an approach, and checks that a second account sees none of it. Start the app first, then:

```bash
python -m eval.download_papers
cd frontend
npm run e2e                                # E2E_BASE_URL=... for another address
```

It needs Chrome and creates accounts, so don't run it against a server whose data matters.

</details>

## License

This project is intended for **academic and educational purposes**.
