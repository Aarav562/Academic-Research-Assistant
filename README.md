# Academic Voice Research Assistant

A simple project.
<!--
Professional README for AURA — Academic Voice Research Assistant
Generated: 2026-08-13
Do not add or claim features that aren't implemented in the repository.
-->

# AURA — Academic Voice Research Assistant

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/streamlit-%3E%3D1.32.0-orange)](https://streamlit.io)
[![LangChain](https://img.shields.io/badge/langchain-yes-4c1)](https://github.com/langchain-ai/langchain)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-%3E%3D0.4.24-lightgrey)](https://www.trychroma.com)

Short, interactive research assistant focused on academic literature: upload PDF papers, index them into a local vector store (Chroma), and run grounded retrieval-augmented generation (RAG) via a LangChain + Gemini-based LLM pipeline. The app exposes a Streamlit UI for conversational research workflows, document ingestion, quick research actions, and local idea saving.

---

## Key Features
- Upload academic PDF papers and index them into a local Chroma vector store (page-level chunking).
- Grounded question answering over uploaded papers using a RAG workflow (retriever → LLM synthesis).
- Agent-based routing (planner) that selects between tools: document search, safe calculator, or web search.
- Save, view, and delete short research ideas locally in `data/research_ideas.json`.
- Lightweight Streamlit UI with system status, KB controls (clear / view), and activity logs.

---

## Architecture Overview

High-level components:
- Streamlit front-end: `app.py` — main interactive UI, upload, chat and action controls.
- Agent orchestration: `agents/` — planner, tool router, prompts, and LangGraph state machine.
- RAG components: `rag/` — PDF ingestion, embedding adapter (Google Generative embeddings), Chroma vectorstore wrapper, and a retriever.
- Utilities: `utils/` — configuration and local helpers (research idea persistence).
- Local storage: `data/chroma/` (Chroma DB persistence) and `data/research_ideas.json` (saved ideas).

Flow (simplified): user query → planner (decides tool) → tool execution (retriever/calculator/web) → response generator (LLM synthesizes answer using retrieved context) → UI.

---

## Tech Stack
- Python 3.10+
- Streamlit (UI)
- LangChain, langchain-google-genai (LLM + embeddings)
- LangGraph (state graph orchestration)
- ChromaDB (vector store via `langchain_chroma`)
- PyMuPDF (PDF text extraction)
- DuckDuckGo search (`duckduckgo-search`) for optional web snippets
- Other libs: `python-dotenv`, `pandas`, `numpy`, `pydantic`

See `requirements.txt` for full dependency versions.

---

## Installation
1. Clone the repository:

```bash
git clone <your-repo-url>
cd Academic-Voice-Research-Assistant
```

2. Create a virtual environment and install dependencies:

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
```

3. Set up environment variables. Create a `.env` file in the project root with at minimum:

```env
# Required: Google API key used by Gemini embeddings & LLM calls
GOOGLE_API_KEY=your_google_api_key_here

# Optional (override defaults)
# GEMINI_MODEL=gemini-2.5-flash
# EMBEDDING_MODEL=models/text-embedding-004
```

Notes:
- The app uses Google Generative AI embeddings and the `langchain_google_genai` integration; a valid `GOOGLE_API_KEY` is required for embedding generation and LLM calls. If it's missing, the UI will show a system warning and the agent will raise an error when invoked.
- Chroma persistence directory is `data/chroma/` and is created automatically on first run.

---

## Configuration & Environment Variables
- `GOOGLE_API_KEY` (required): API key used for Gemini model calls and embeddings.
- `GEMINI_MODEL` (optional): model string used by the LLM integration (default: `gemini-2.5-flash`).
- `EMBEDDING_MODEL` (optional): embedding model (default: `models/text-embedding-004`).

Other configurable parameters live in `utils/config.py`:
- `CHUNK_SIZE` / `CHUNK_OVERLAP` — controls PDF chunking behavior.
- `TOP_K` — number of retrieved passages used for generation.

---

## Running the App
Start the Streamlit app locally:

```bash
streamlit run app.py
```

The UI will open in your default browser (usually at `http://localhost:8501`).

Typical workflow:
1. Use the sidebar to upload one or more academic PDF files (.pdf).
2. Click `Process & Index Papers` to extract, chunk, embed, and store vectors in Chroma.
3. Ask research questions in the chat input — the agent will decide whether to use the document retriever, safe calculator, or a web search tool and return a structured answer.

---

## Usage Examples
- Ask a grounded question about uploaded papers: "Summarize the main findings about X from the uploaded papers." The assistant will return an answer grounded in extracted passages and list sources when available.
- Compare methods: "Compare the methodology used in Paper A vs Paper B." — upload both PDFs and ask for a comparison.
- Math / calculations: "Calculate the Cohen's d for these group means: ..." — the `calculator` tool can handle safe arithmetic expressions.
- Quick research action: press `Suggest Research Gaps & Directions` for an automated prompt using the indexed KB.
- Save an idea via the sidebar popover; saved ideas are stored in `data/research_ideas.json`.

---

## Project Structure

- `app.py` — Streamlit frontend and orchestration of UI actions.
- `agents/`
	- `agent.py` — agent workflow (planner, tool execution, response generation) and LangGraph StateGraph wiring.
	- `prompts.py` — system and planner prompts used by the agent.
	- `tools.py` — tool implementations: `search_research_papers_tool`, `safe_calculator_tool`, `web_search_tool`.
	- `state.py` — typed AgentState definition.
- `rag/`
	- `ingest.py` — PDF extraction (PyMuPDF), page-level doc creation, and chunking.
	- `embeddings.py` — embedding adapter to Google Generative embeddings.
	- `vectorstore.py` — Chroma DB initialization, clearing and stats helpers.
	- `retriever.py` — similarity search wrapper returning chunks and source metadata.
- `utils/`
	- `config.py` — environment loading and runtime configuration values.
	- `helpers.py` — local persistence for research ideas and small helpers.
- `requirements.txt` — pinned dependency list.
- `.gitignore`

---

## Limitations & Notes
- The project relies on Google Generative AI (Gemini) via `langchain_google_genai`. Access requires a valid `GOOGLE_API_KEY` and may incur usage costs.
- The app performs page-level extraction and chunking; citation references are the uploaded filename and page number but do not include canonical bibliographic metadata.
- The web-search tool uses `duckduckgo-search` for short snippets only; it is intended as a fallback when the planner selects `web_search`.
- This README documents only implemented features; no extra capabilities are claimed beyond what's present in the repository.

---

## Future Improvements
- Add document metadata extraction (title, authors, year) and present canonical citations.
- Add unit and integration tests for ingestion, retrieval, and agent decision logic.
- Add authentication and multi-user persistence for a collaborative research workspace.
- Improve UI with pagination for long source lists and richer source preview (highlighted snippets).
- Provide an option to export saved research ideas to Markdown or CSV.

---

## Contributing
Contributions welcome. Please open issues or pull requests that are focused and include tests where appropriate.

---


**Implemented vs Optional / Planned**

- **Currently implemented in this repository:** Streamlit UI (`app.py`), LangGraph-based agent orchestration (`agents/agent.py`), RAG components backed by ChromaDB (`rag/`), PDF ingestion with PyMuPDF (`rag/ingest.py`), basic web-search fallback via DuckDuckGo, and local idea persistence in `data/research_ideas.json`.

## Planned / Recommended Integrations (Roadmap)

This project ships a working RAG-enabled research assistant. The following items are recommended next steps to reach the full feature set described in the project specification. Each item includes a short rationale, rough priority, and minimal implementation notes so contributors can pick them up.

- **Voice Stack (STT & TTS)** — Priority: High
	- Rationale: Enable voice-first interaction and audio responses using a reliable local or cloud stack.
	- Components: `audio-recorder-streamlit` (UI recorder), `faster-whisper` or `SpeechRecognition` (STT), and `edge-tts` for neural TTS playback.
	- Minimal tasks: Add a `voice/` module with `speech_to_text.py`, `text_to_speech.py`, and `audio_utils.py`; integrate recorder widget into `app.py` and add a toggle for voice output.
	- Env / config: `EDGE_TTS_VOICE`, `EDGE_TTS_RATE`, optional `WHISPER_MODEL_PATH`.

- **Local LLM & Embeddings (Ollama + nomic)** — Priority: High (optional alternative)
	- Rationale: Support fully local inference for privacy/offline usage using Ollama models (e.g., `llama3.2`) and `nomic-embed-text` embeddings.
	- Minimal tasks: Add an `embeddings_ollama.py` adapter, a small `llm_ollama.py` wrapper, and a feature flag in `utils/config.py` to select the runtime (`GOOGLE` vs `OLLAMA`).
	- Commands: `ollama pull llama3.2` and `ollama pull nomic-embed-text` (document in README and add `OLLAMA_BASE_URL` env var).

- **Tavily AI Web Search Integration** — Priority: Medium
	- Rationale: Replace or augment DuckDuckGo fallback with Tavily AI for more research-focused web results.
	- Minimal tasks: Add a `tools/tavily.py` connector and a `TAVILY_API_KEY` env var. Keep DuckDuckGo as a resilient fallback when the key or network is unavailable.

- **Document Metadata Extraction & Citation Support** — Priority: Medium
	- Rationale: Extract title, authors, year, and produce canonical citations (APA/MLA) for answers grounded in uploaded PDFs.
	- Minimal tasks: Enhance `rag/ingest.py` to attempt metadata scraping, and persist structured metadata into chunk metadata. Add citation formatting helpers in `utils/helpers.py`.

- **Export & Collaboration Features** — Priority: Low → Medium
	- Rationale: Allow export of saved research ideas and session transcripts (Markdown/CSV). Add optional multi-user persistence via simple auth + SQLite or file-backed store.
	- Minimal tasks: Add `utils/export.py`, implement `Export` UI action, and document migration steps.

- **Testing, CI, and Packaging** — Priority: High
	- Rationale: Increase stability and enable reproducible builds and contributions.
	- Minimal tasks: Add unit tests for `rag/ingest.py`, `rag/retriever.py`, and `agents/tools.py`; add a GitHub Actions workflow to run tests and linting.

- **UX Improvements** — Priority: Low → Medium
	- Rationale: Improve long-running job UX (indexing progress), source snippet highlighting, and pagination for large KBs.
	- Minimal tasks: Add progress bars to ingestion, add snippet highlighting in source preview, and lazy-load paper lists in the sidebar.

How to contribute: pick a roadmap item, open an issue with the short plan and preferred approach, branch from `main`, implement, add tests where applicable, and open a PR. Label PRs with the roadmap item (e.g., `feature/voice-stack`).

---

## Notes

- This section is a living roadmap; priorities may change depending on user needs and resource constraints. If you want, I can scaffold `voice/` and add a `.env.example` with the recommended variables to accelerate development.



