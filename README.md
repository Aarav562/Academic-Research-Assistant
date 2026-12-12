# 🔬 ARA — Academic Research Assistant

> **Voice-first & text-capable agentic AI research assistant for academic literature synthesis, RAG, and research gap discovery.**

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit)
![LangGraph](https://img.shields.io/badge/Agent-LangGraph-0055FF)
![Ollama](https://img.shields.io/badge/LLM-Ollama%20%28llama3.2%29-black)
![ChromaDB](https://img.shields.io/badge/VectorDB-ChromaDB-purple)
![Edge-TTS](https://img.shields.io/badge/TTS-Edge--TTS-green)

---

## 📌 Overview

**ARA (Academic Research Assistant)** is designed to help students, researchers, and academics interact naturally with dense academic literature.

Instead of manually skimming hundreds of PDF pages, users can **speak directly to ARA or type queries** to:

* 📚 Retrieve information from academic papers
* 🔍 Receive grounded, source-backed answers
* ⚖️ Compare methodologies across papers
* ⚠️ Analyze limitations and weaknesses
* 💡 Discover potential research gaps
* 💾 Store promising research ideas locally

ARA uses **LangGraph** to implement an agentic workflow that dynamically decides whether to:

* Retrieve relevant PDF passages from the local knowledge base
* Perform web searches for recent advancements
* Execute mathematical calculations
* Use conversation memory to understand contextual follow-up questions

---

## 🏗️ System Architecture

```text
                         ┌─────────────────────────┐
                         │    User Interaction     │
                         │   (Voice / Keyboard)    │
                         └────────────┬────────────┘
                                      │
                ┌─────────────────────┴─────────────────────┐
                ▼                                           ▼
       🎙️ Spoken Audio                               ⌨️ Typed Query
                │                                           │
       ┌────────▼─────────┐                                 │
       │  Speech-to-Text  │                                 │
       │ Whisper /        │                                 │
       │ SpeechRecognition│                                 │
       └────────┬─────────┘                                 │
                │                                           │
                └─────────────────────┬─────────────────────┘
                                      │
                                      ▼
                         ┌─────────────────────────┐
                         │   ARA LangGraph Agent   │
                         │      Planner Node       │
                         └────────────┬────────────┘
                                      │
          ┌───────────────────────────┼───────────────────────────┐
          ▼                           ▼                           ▼
   ┌──────────────┐           ┌──────────────┐           ┌──────────────┐
   │   ChromaDB   │           │  Tavily AI   │           │  Safe Math   │
   │   Paper RAG  │           │  Web Search  │           │  Calculator  │
   └───────┬──────┘           └───────┬──────┘           └───────┬──────┘
           │                          │                          │
           └──────────────────────────┼──────────────────────────┘
                                      │
                                      ▼
                         ┌─────────────────────────┐
                         │    LLM Response Node    │
                         │        (Ollama)         │
                         └────────────┬────────────┘
                                      │
                    ┌─────────────────┴─────────────────┐
                    ▼                                   ▼
        📄 Text Response + Citations             🔊 Text-to-Speech
          (Streamlit UI)                          (Edge-TTS Audio)
```

---

## ✨ Key Features

### 🎙️ Dual Interaction Mode

Seamlessly switch between **hands-free voice commands** and traditional **keyboard-based chat**.

### 📄 Page-Grounded RAG

Retrieves relevant paper passages using **ChromaDB** and **PyMuPDF**, providing exact **file name and page number citations**.

### 🌐 Enhanced Web Research

Uses the **Tavily AI API** for real-time web discovery, with **DuckDuckGo** as a fallback.

### 🧠 Agentic Workflow

LangGraph-driven routing follows a:

**Planner ➔ Tool Execution ➔ Synthesis**

workflow, with visible execution trails directly in the UI.

### 💡 Research Gap Analysis & Idea Saver

Synthesizes underexplored research directions from uploaded literature and saves promising research ideas to local **JSON storage**.

---

## 📂 Project Structure

```text
ARA/
│
├── app.py                        # Main Streamlit web UI & event controller
├── requirements.txt              # Python dependencies
├── .gitignore                    # Git exclusion configuration
├── README.md                     # Project documentation
│
├── agents/                       # Agentic Intelligence (LangGraph)
│   ├── agent.py                  # Graph nodes, workflow builder, & runner
│   ├── state.py                  # AgentState TypedDict schema
│   ├── tools.py                  # Tools (RAG search, Tavily web search, calculator)
│   └── prompts.py                # System prompts & routing instructions
│
├── rag/                          # RAG & Document Pipeline
│   ├── embeddings.py             # Ollama embedding wrapper (bge-m3, optional task prefixes)
│   ├── ingest.py                 # PDF cleaning, chunking + contextual headers, idempotent indexing
│   ├── retriever.py              # Hybrid BM25 + dense (MMR) retrieval, RRF fusion, cross-encoder rerank
│   ├── settings.py               # RAGSettings: one object describing the whole pipeline
│   ├── text_processing.py        # Block-aware PDF text extraction & cleanup
│   └── vectorstore.py            # Vector store management & safe clearing
│
├── eval/                         # RAG benchmark (test set, metrics, experiments, reports)
│
├── tests/                        # Unit and UI tests
│
├── voice/                        # Voice Processing Layer
│   ├── __init__.py
│   ├── speech_to_text.py         # Speech recognition & Whisper handler
│   ├── text_to_speech.py         # Edge-TTS synthesizer & text cleaner
│   └── audio_utils.py            # Temporary audio file pathing & auto-cleanup
│
├── data/                         
│   └── research_ideas.json       # Saved research ideas database
│
└── utils/                        # Helper Utilities
    ├── config.py                 # Central configuration & path constants
    └── helpers.py                # Research idea CRUD JSON helpers
```

---

## ⚙️ Prerequisites & Installation

### 1. Requirements

Before running ARA, make sure you have the following installed:

* **Python:** Version **3.10 or higher**
* **Ollama:** Installed and running locally

👉 [Download Ollama](https://ollama.com/download)

---

### 2. Clone the Repository

```bash
git clone https://github.com/Aarav562/Academic-Voice-Research-Assistant.git
cd Academic-Voice-Research-Assistant
```

---

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

#### Windows

```bash
venv\Scripts\activate
```

#### macOS / Linux

```bash
source venv/bin/activate
```

---

### 4. Install Python Dependencies

```bash
pip install -r requirements.txt
```

---

### 5. Download Local Ollama Models

Ensure Ollama is running:

```bash
ollama serve
```

Then pull the required LLM and embedding models:

```bash
ollama pull llama3.2
ollama pull bge-m3
```

---

## 🔑 Environment Variables

Create a `.env` file in the project root directory, or copy the provided `.env.example` file.

```env
# Local Ollama Configuration
OLLAMA_BASE_URL=http://localhost:11434
LLM_MODEL=llama3.2
EMBEDDING_MODEL=bge-m3

# Web Search Integration (Optional but Recommended)
TAVILY_API_KEY=your_tavily_api_key_here
```

> **Note:** If `TAVILY_API_KEY` is omitted, ARA automatically falls back to **DuckDuckGo** for web search.

---

## 🚀 Running the Application

Launch the Streamlit application:

```bash
streamlit run app.py
```

Once started, the application will be available at:

```text
http://localhost:8501
```

The application should open automatically in your default browser.

---

## ✅ Tests

```bash
python -m unittest discover -s tests -t .
```

The tests use stand-ins for Ollama, audio and web search, so nothing else needs to be running.

---

## 🧪 Example Demo Walkthrough

### 📄 1. Upload Documents

Open the sidebar and upload research papers such as:

* `FedAvg.pdf`
* `FedProx.pdf`

Then click:

**Process & Index Papers**

---

### 🎙️ 2. Ask a Voice Query

Click the microphone button under **Talk to ARA** and say:

> **"Compare FedAvg and FedProx based on the uploaded papers."**

After stopping the recording, ARA will:

1. 🎙️ Transcribe your voice query.
2. 🧠 Route the query through the RAG pipeline.
3. 🔍 Retrieve relevant passages from ChromaDB.
4. ✍️ Generate a grounded answer.
5. 📄 Display the source **file names and page numbers**.
6. 🔊 Read the response aloud.

---

### 💬 3. Contextual Follow-Up

Ask another question using either voice or text:

> **"What are its main limitations?"**

ARA uses the conversation history to resolve **"its"** to the previously discussed topic.

This allows conversations to remain contextual instead of requiring users to repeat the complete question every time.

---

### 💡 4. Research Gap Synthesis & Saving Ideas

Click:

**💡 Suggest Research Gaps & Directions**

Review the generated research directions and click:

**➕ Save Custom Research Idea**

Promising ideas are stored directly in ARA's local research idea repository and can be accessed from the sidebar.

---

## 📊 Evaluation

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

**Want faster answers?** Set `USE_RERANKER = False` in `utils/config.py`. Retrieval drops from about 10 s to about 0.1 s on CPU. Recall@8 stays at 72.9%, still a significant gain over the original, but ranking gets somewhat worse.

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

> ⚠️ **Upgrading from an older version:** the vector store collection name now includes a fingerprint of the ingestion settings (chunking, cleaning, embedding model). Papers indexed by the old pipeline won't show up anymore, so upload your PDFs again. Uploading the same PDF twice now replaces its chunks instead of duplicating them.

---

## 🛡️ Troubleshooting & Notes

### 🪟 Windows File Lock When Clearing the Database

ChromaDB can keep SQLite file locks open while the application is running.

To avoid requiring a server restart, ARA uses an API-level collection clearance through:

```python
collection.delete()
```

inside:

```text
rag/vectorstore.py
```

This allows the **Clear KB** functionality to work immediately on Windows.

---

### 🌐 Offline & Network Reliability

`voice/speech_to_text.py` prioritizes fast web-based speech recognition and falls back to **local faster-whisper** when necessary.

If Hugging Face network requests fail, ARA automatically switches to the fallback mechanism so that speech recognition does not remain stuck waiting for a network response.

---

### 🎙️ Microphone Permissions

If voice input is not working:

1. Check that your microphone is connected.
2. Ensure your browser has permission to access the microphone.
3. Refresh the application after granting permission.
4. Check your operating system's microphone permissions.

---

## 📝 Notes

* The **Ollama LLM and embedding models run locally**, reducing dependence on external LLM APIs.
* **Tavily AI** is optional and is used for enhanced web research.
* **DuckDuckGo** provides a fallback when Tavily is unavailable.
* ChromaDB stores the local vector database used by the document RAG pipeline.
* Research ideas are stored locally in `data/research_ideas.json`.

---

## 🎯 Intended Use

ARA is designed primarily for:

* 🎓 Students conducting literature reviews
* 🔬 Academic researchers exploring research gaps
* 📚 Researchers comparing multiple papers
* 🧠 Literature synthesis and knowledge discovery
* 💡 Brainstorming potential research directions
* 🎙️ Hands-free academic research workflows

---

## ⭐ Why ARA?

Traditional document-based AI workflows often require users to repeatedly upload papers and manually formulate questions.

ARA aims to provide a more **persistent, agentic, and interactive research experience** by combining:

**Voice + RAG + Web Search + Agentic Routing + Conversation Memory + Research Gap Discovery**

into a single academic research workflow.

---

## 📜 License

This project is intended for **academic and educational purposes**.

Please refer to the repository for the applicable license and usage terms.
