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

**ARA** (Academic Research Assistant) is designed to help students, researchers, and academics interact naturally with dense academic literature. Instead of manually skimming hundreds of PDF pages, users can speak directly to ARA or type queries to receive grounded, source-backed answers, compare methodologies across papers, analyze limitations, generate new research gaps, and store ideas locally.

ARA uses **LangGraph** to implement a true agentic workflow—dynamically deciding whether to retrieve vector-embedded PDF passages, execute a web search for recent advancements, perform math calculations, or answer using conversation memory.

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
      🎙️ Spoken Audio                              ⌨️ Typed Query
               │                                           │
      [ Speech-to-Text ]                                   │
   (Whisper / SpeechRecognition)                           │
               │                                           │
               └─────────────────────┬─────────────────────┘
                                     │
                                     ▼
                        ┌─────────────────────────┐
                        │    ARA LangGraph Agent  │
                        │      (Planner Node)     │
                        └────────────┬────────────┘
                                     │
        ┌────────────────────────────┼────────────────────────────┐
        ▼                            ▼                            ▼
┌──────────────┐             ┌──────────────┐             ┌──────────────┐
│  ChromaDB    │             │  Tavily AI   │             │  Safe Math   │
│  Paper RAG   │             │  Web Search  │             │  Calculator  │
└───────┬──────┘             └───────┬──────┘             └───────┬──────┘
        │                            │                            │
        └────────────────────────────┼────────────────────────────┘
                                     │
                                     ▼
                        ┌─────────────────────────┐
                        │   LLM Response Node     │
                        │       (Ollama)          │
                        └────────────┬────────────┘
                                     │
        ┌────────────────────────────┴────────────────────────────┐
        ▼                                                         ▼
📄 Text Response + Citations                              🔊 Text-to-Speech
 (Rendered in Streamlit UI)                                (Edge-TTS Audio)


## ✨ Key Features

* 🎙️ **Dual Interaction Mode**
  Seamlessly switch between hands-free voice commands and traditional keyboard chat.

* 📄 **Page-Grounded RAG**
  Retrieves relevant paper passages using **ChromaDB** and **PyMuPDF**, providing exact **file name and page number citations**.

* 🌐 **Enhanced Web Research**
  Uses the **Tavily AI API** for real-time web discovery, with **DuckDuckGo** as a fallback.

* 🧠 **Agentic Workflow**
  LangGraph-driven routing — **Planner ➔ Tool Execution ➔ Synthesis** — with visible execution trails directly in the UI.

* 💡 **Research Gap Analysis & Idea Saver**
  Synthesizes underexplored research directions from uploaded literature and saves promising research ideas to local **JSON storage**.


## Project Structure

ARA/
│
├── app.py                      # Main Streamlit web UI & event controller
├── requirements.txt            # Python dependencies
├── .env.example                # Template for environment variables
├── .gitignore                  # Git exclusion configuration
├── README.md                   # Project documentation
│
├── agents/                     # Agentic Intelligence (LangGraph)
│   ├── agent.py                # Graph nodes, workflow builder, & runner
│   ├── state.py                # AgentState TypedDict schema
│   ├── tools.py                # Tools (RAG search, Tavily web search, calculator)
│   └── prompts.py              # System prompts & routing instructions
│
├── rag/                        # RAG & Document Pipeline
│   ├── embeddings.py           # Ollama embedding wrapper (nomic-embed-text)
│   ├── ingest.py               # PyMuPDF parser & text splitter
│   ├── retriever.py            # ChromaDB similarity/MMR retrieval
│   └── vectorstore.py          # Vector store management & safe clearing
│
├── voice/                      # Voice Processing Layer
│   ├── __init__.py
│   ├── speech_to_text.py       # Speech recognition & Whisper handler
│   ├── text_to_speech.py       # Edge-TTS synthesizer & text cleaner
│   └── audio_utils.py          # Temporary audio file pathing & auto-cleanup
│
├── data/                       # Local Storage (Excluded from Git)
│   ├── chroma/                 # ChromaDB persistent store
│   ├── audio/                  # Temporary generated audio files
│   └── research_ideas.json     # Saved research ideas database
│
└── utils/                      # Helper Utilities
    ├── config.py               # Central configuration & path constants
    └── helpers.py              # Research idea CRUD JSON helpers


## ⚙️ Prerequisites & Installation

### 1. Requirements

Before running ARA, make sure you have the following installed:

* **Python:** Version **3.10 or higher**
* **Ollama:** Installed and running locally
  [Download Ollama](https://ollama.com/download?utm_source=chatgpt.com)

### 2. Clone the Repository

```bash
git clone https://github.com/your-username/ARA.git
cd ARA
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

Activate the virtual environment:

**Windows:**

```bash
venv\Scripts\activate
```

**macOS / Linux:**

```bash
source venv/bin/activate
```

### 4. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 5. Download Local Ollama Models

Ensure Ollama is running:

```bash
ollama serve
```

Then pull the required LLM and embedding models:

```bash
ollama pull llama3.2
ollama pull nomic-embed-text
```

---

## 🔑 Environment Variables

Create a `.env` file in the project root directory, or copy the provided `.env.example`:

```env
# Local Ollama Configuration
OLLAMA_BASE_URL=http://localhost:11434
LLM_MODEL=llama3.2
EMBEDDING_MODEL=nomic-embed-text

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

## 🧪 Example Demo Walkthrough

### 📄 1. Upload Documents

Open the sidebar, upload research papers such as:

* `FedAvg.pdf`
* `FedProx.pdf`

Then click **Process & Index Papers**.

### 🎙️ 2. Ask a Voice Query

Click the microphone button under **Talk to ARA** and say:

> "Compare FedAvg and FedProx based on the uploaded papers."

After stopping the recording, ARA will:

1. Transcribe your voice query.
2. Route the query through the RAG pipeline.
3. Retrieve relevant passages from ChromaDB.
4. Generate a grounded answer.
5. Display the source **file names and page numbers**.
6. Read the response aloud.

### 💬 3. Contextual Follow-Up

Ask another question using either voice or text:

> "What are its main limitations?"

ARA uses the conversation history to resolve **"its"** to the previously discussed topic.

### 💡 4. Research Gap Synthesis & Saving Ideas

Click:

**💡 Suggest Research Gaps & Directions**

Review the generated research directions and click:

**➕ Save Custom Research Idea**

Promising ideas are stored directly in ARA's local research idea repository and can be accessed from the sidebar.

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

### 🌐 Offline & Network Reliability

`voice/speech_to_text.py` prioritizes fast web-based speech recognition and falls back to **local faster-whisper** when necessary.

If Hugging Face network requests fail, ARA automatically switches to the fallback mechanism so that speech recognition does not remain stuck waiting for a network response.

### 🎙️ Microphone Permissions

If voice input is not working:

1. Check that your microphone is connected.
2. Ensure your browser has permission to access the microphone.
3. Refresh the application after granting permission.
4. Check your operating system's microphone permissions.
