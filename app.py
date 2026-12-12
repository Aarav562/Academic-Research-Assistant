import os
import streamlit as st
from audio_recorder_streamlit import audio_recorder

from rag.ingest import process_and_index_pdfs
from rag.vectorstore import clear_vectorstore, get_indexed_stats
from agents.agent import run_ara_agent
from utils.config import LLM_MODEL, AVAILABLE_VOICES, TAVILY_API_KEY
from utils.helpers import load_research_ideas, save_research_idea, delete_research_idea, check_ollama
from voice import transcribe_audio, synthesize_speech

st.set_page_config(
    page_title="ARA — Academic Voice Research Assistant",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded"
)


st.markdown("""
<style>
    .main-header {
        font-size: 2.2rem;
        font-weight: 700;
        color: #1E88E5;
        margin-bottom: 0px;
    }
    .sub-header {
        font-size: 1.0rem;
        color: #94a3b8;
        margin-bottom: 20px;
    }
    .voice-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 18px;
        text-align: center;
        margin-bottom: 20px;
    }
    .activity-box {
        background-color: #1e293b;
        color: #f1f5f9;
        border-left: 4px solid #3b82f6;
        padding: 12px 16px;
        border-radius: 6px;
        margin-bottom: 15px;
        font-size: 0.88rem;
        line-height: 1.5;
    }
    .source-tag {
        background-color: #e3f2fd;
        color: #0d47a1;
        padding: 3px 8px;
        border-radius: 12px;
        font-size: 0.8rem;
        font-weight: 500;
        margin-right: 5px;
    }
    .idea-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 12px;
        margin-bottom: 10px;
    }
</style>
""", unsafe_allow_html=True)

# Session State Initialization
if "messages" not in st.session_state:
    st.session_state.messages = []
if "activities" not in st.session_state:
    st.session_state.activities = []
if "last_sources" not in st.session_state:
    st.session_state.last_sources = []
if "last_processed_audio" not in st.session_state:
    st.session_state.last_processed_audio = None
if "index_result" not in st.session_state:
    st.session_state.index_result = None


@st.cache_data(ttl=15, show_spinner=False)
def ollama_status():
    return check_ollama()


# --- SIDEBAR ---
with st.sidebar:
    st.markdown("## 🔬 ARA")
    st.markdown("*Academic Research Assistant*")
    st.divider()

    # System Status
    st.markdown("### ⚙️ System Status")
    ollama_ok, ollama_problem = ollama_status()
    if ollama_ok:
        st.success(f"LLM Connected (Ollama: {LLM_MODEL})")
    else:
        st.error(ollama_problem)
    
    if TAVILY_API_KEY:
        st.info("🌐 Web Search: **Tavily AI Active**")
    else:
        st.caption("🌐 Web Search: DuckDuckGo Fallback")

    # Voice Settings
    st.divider()
    st.markdown("### 🎙️ Voice Settings")
    selected_voice_label = st.selectbox("ARA Voice", list(AVAILABLE_VOICES.keys()))
    selected_voice = AVAILABLE_VOICES[selected_voice_label]
    
    speed_option = st.select_slider("Speaking Speed", options=["Slow", "Normal", "Fast"], value="Normal")
    speed_map = {"Slow": "-15%", "Normal": "+0%", "Fast": "+20%"}
    selected_rate = speed_map[speed_option]
    
    auto_play_audio = st.checkbox("Automatically Play Speech Responses", value=True)

    # Vector Store / PDF Section
    st.divider()
    st.markdown("### 📚 Knowledge Base")
    
    uploaded_files = st.file_uploader(
        "Upload Academic PDFs", 
        type=["pdf"], 
        accept_multiple_files=True
    )
    
    if uploaded_files:
        if st.button("Process & Index Papers", type="primary", use_container_width=True):
            with st.spinner("Processing & Indexing PDFs..."):
                try:
                    st.session_state.index_result = process_and_index_pdfs(uploaded_files)
                except Exception as e:
                    print(f"Error indexing PDFs: {e}")
                    st.session_state.index_result = {"error": True}
                st.rerun()

    # Shown after the rerun, so the paper counts below are already up to date
    if index_result := st.session_state.index_result:
        st.session_state.index_result = None
        if index_result.get("error"):
            st.error("Indexing failed. Papers you had already indexed were kept. Check that Ollama is running, then try again.")
        else:
            if index_result["processed_files"]:
                st.success(f"Indexed {index_result['total_chunks']} chunks from "
                           f"{len(index_result['processed_files'])} papers.")
            for failed in index_result["failed_files"]:
                st.warning(f"Skipped `{failed['file']}`: {failed['reason']}.")

    # Stats Display
    stats = get_indexed_stats()
    st.info(f"**Indexed Papers:** {stats['distinct_papers']}\n\n**Total Chunks:** {stats['total_chunks']}")
    
    if stats['paper_names']:
        with st.expander("📄 View Uploaded Papers"):
            for paper in stats['paper_names']:
                st.markdown(f"• `{paper}`")

    # Action Controls
    col_c1, col_c2 = st.columns(2)
    with col_c1:
        if st.button("Clear Chat", use_container_width=True):
            st.session_state.messages = []
            st.session_state.activities = []
            st.session_state.last_sources = []
            # last_processed_audio is kept: the recorder still returns the old recording,
            # and forgetting it would ask that question again.
            st.rerun()
    with col_c2:
        if st.button("Clear KB", use_container_width=True):
            clear_vectorstore()
            st.toast("Knowledge base cleared!")
            st.rerun()

    # Saved Research Ideas Section
    st.divider()
    st.markdown("### 💡 Saved Research Ideas")
    ideas = load_research_ideas()
    
    if not ideas:
        st.caption("No research ideas saved yet.")
    else:
        for idea in ideas:
            with st.expander(f"📌 {idea['title']}"):
                st.markdown(f"**Description:**\n{idea['description']}")
                st.markdown(f"**Potential Approach:**\n{idea['potential_approach']}")
                st.caption(f"Created: {idea['created_at']}")
                if st.button("Delete", key=f"del_{idea['id']}", type="secondary"):
                    delete_research_idea(idea['id'])
                    st.rerun()

# --- MAIN APP AREA ---
st.markdown("<div class='main-header'>🔬 ARA</div>", unsafe_allow_html=True)
st.markdown("<div class='sub-header'>Academic Research Assistant — Intelligent Literature Synthesis & RAG</div>", unsafe_allow_html=True)

# --- VOICE INTERFACE CARD ---
st.markdown("<div class='voice-card'>", unsafe_allow_html=True)
st.markdown("### 🎙️ Talk to ARA")
st.caption("Click the microphone below, ask your research question, and click again to stop.")

# Audio Recorder Component
audio_bytes = audio_recorder(
    text="",
    recording_color="#e11d48",
    neutral_color="#3b82f6",
    icon_name="microphone",
    icon_size="2x"
)
st.markdown("</div>", unsafe_allow_html=True)

# Process Voice Input
if audio_bytes and audio_bytes != st.session_state.last_processed_audio:
    st.session_state.last_processed_audio = audio_bytes
    
    with st.status("🎙️ Processing voice input...", expanded=True) as status:
        st.write("📝 Transcribing speech to text...")
        transcript = transcribe_audio(audio_bytes)
        
        if transcript:
            st.write(f"**Transcript:** *\"{transcript}\"*")
            status.update(label="✓ Voice input transcribed!", state="complete", expanded=False)
            
            # Append transcribed voice query to chat
            st.session_state.messages.append({
                "role": "user", 
                "content": transcript,
                "is_voice": True
            })
            st.rerun()
        else:
            status.update(label="❌ Couldn't understand audio. Please try speaking again.", state="error")

# Capture Keyboard Input
if user_input := st.chat_input("Ask a research question, compare papers, or request calculations..."):
    st.session_state.messages.append({
        "role": "user", 
        "content": user_input,
        "is_voice": False
    })
    st.rerun()

# --- DISPLAY CHAT MESSAGES & RESPONSES ---
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        
        # Audio Player for Assistant Voice Responses
        if message.get("audio_path") and os.path.exists(message["audio_path"]):
            st.audio(message["audio_path"], format="audio/mp3")

        # Sources expander (Supports both Web URLs & PDF page citations)
        if "sources" in message and message["sources"]:
            with st.expander("📚 View Grounded Sources"):
                for src in message["sources"]:
                    if src.get("url"):
                        st.markdown(f"🌐 **[{src['source']}]({src['url']})** *(Web Source)*")
                    else:
                        st.markdown(f"📄 **{src['source']}** — Page {src['page']} *(Relevance: {src['score']})*")

# --- AGENT EXECUTION LOOP (SINGLE AGENT FOR BOTH VOICE & TEXT) ---
if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
    latest_user_message = st.session_state.messages[-1]["content"]
    was_voice_query = st.session_state.messages[-1].get("is_voice", False)
    
    with st.chat_message("assistant"):
        activity_container = st.empty()
        response_container = st.empty()
        
        with st.spinner("🧠 ARA Agent is researching..."):
            # Run LangGraph Agent (Routes query, RAG, tools, conversation memory)
            history = [m for m in st.session_state.messages[:-1] if not m.get("is_error")]
            try:
                agent_result = run_ara_agent(latest_user_message, history)
            except Exception as e:
                print(f"Agent error: {e}")
                ollama_status.clear()
                ok, problem = ollama_status()
                # Saved as a reply so the failed question isn't retried on every rerun
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": "⚠️ I couldn't answer that. " + (
                        "Something went wrong while generating the answer." if ok else problem
                    ) + " Please ask again once it's fixed.",
                    "is_error": True
                })
                st.rerun()
            
            # Display Agent Activity Log
            activities = agent_result.get("activities", [])
            if activities:
                activity_html = "<div class='activity-box'><b>ARA Agent Execution Trail:</b><br>"
                for act in activities:
                    activity_html += f"{act}<br>"
                activity_html += "</div>"
                activity_container.markdown(activity_html, unsafe_allow_html=True)
            
            # Display Final Answer Text
            final_answer = agent_result.get("final_answer", "")
            response_container.markdown(final_answer)
            
            # Synthesize Speech Response (TTS)
            audio_path = ""
            if auto_play_audio or was_voice_query:
                with st.spinner("🔊 Synthesizing speech response..."):
                    audio_path = synthesize_speech(
                        final_answer, 
                        voice=selected_voice, 
                        rate=selected_rate
                    )
                    if audio_path and os.path.exists(audio_path):
                        st.audio(audio_path, format="audio/mp3", autoplay=True)
            
            # Display Sources
            sources = agent_result.get("sources", [])
            if sources:
                with st.expander("📚 View Grounded Sources"):
                    for src in sources:
                        if src.get("url"):
                            st.markdown(f"🌐 **[{src['source']}]({src['url']})** *(Web Source)*")
                        else:
                            st.markdown(f"📄 **{src['source']}** — Page {src['page']} *(Relevance: {src['score']})*")
                        
            # Save Assistant State & Rerun
            st.session_state.messages.append({
                "role": "assistant",
                "content": final_answer,
                "sources": sources,
                "audio_path": audio_path
            })
            st.session_state.last_sources = sources
            st.rerun()

# --- RESEARCH ACTION BAR ---
st.divider()
st.markdown("### ⚡ Quick Research Actions")

col_a1, col_a2 = st.columns(2)

with col_a1:
    if st.button("💡 Suggest Research Gaps & Directions", use_container_width=True):
        gap_query = "Based on the uploaded research papers, suggest three potential underexplored research gaps and proposed directions."
        st.session_state.messages.append({"role": "user", "content": gap_query, "is_voice": True})
        st.rerun()

with col_a2:
    with st.popover("➕ Save Custom Research Idea", use_container_width=True):
        st.markdown("#### Save Research Idea")
        title = st.text_input("Idea Title")
        desc = st.text_area("Description")
        approach = st.text_area("Potential Approach / Methodology")
        
        if st.button("Save to Knowledge Base", type="primary"):
            if title and desc:
                src_list = [s['source'] for s in st.session_state.last_sources] if st.session_state.last_sources else []
                save_research_idea(title, desc, approach, src_list)
                st.success("Research idea saved successfully!")
                st.rerun()
            else:
                st.warning("Please provide both a Title and Description.")