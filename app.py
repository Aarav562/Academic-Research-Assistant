import streamlit as st
from rag.ingest import process_and_index_pdfs
from rag.vectorstore import clear_vectorstore, get_indexed_stats
from agents.agent import run_aura_agent
from utils.config import LLM_MODEL
from utils.helpers import load_research_ideas, save_research_idea, delete_research_idea

# Set Page Configuration
st.set_page_config(
    page_title="AURA — Academic Voice Research Assistant",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling (Dark & Light Mode Compatible Theme)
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

# --- SIDEBAR ---
with st.sidebar:
    st.markdown("## 🔬 AURA")
    st.markdown("*Academic Voice Research Assistant*")
    st.divider()

    # System Status
    st.markdown("### ⚙️ System Status")
    st.success(f"LLM Connected (Ollama: {LLM_MODEL})")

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
                res = process_and_index_pdfs(uploaded_files)
                st.toast(f"Successfully indexed {res['total_chunks']} chunks from {len(res['processed_files'])} papers!")
                st.rerun()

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
st.markdown("<div class='main-header'>🔬 AURA</div>", unsafe_allow_html=True)
st.markdown("<div class='sub-header'>Academic Voice Research Assistant — Intelligent Literature Synthesis & RAG</div>", unsafe_allow_html=True)

# 1. Capture user input from the chat bar
if user_input := st.chat_input("Ask a research question, compare papers, or request calculations..."):
    st.session_state.messages.append({"role": "user", "content": user_input})
    st.rerun()

# 2. Display all historical Chat Messages
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        
        # Display sources if present in assistant response metadata
        if "sources" in message and message["sources"]:
            with st.expander("📚 View Grounded Sources"):
                for src in message["sources"]:
                    st.markdown(f"📄 **{src['source']}** — Page {src['page']} *(Relevance: {src['score']})*")

# 3. Check if the latest message is a User query waiting for an Assistant response
if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
    latest_user_message = st.session_state.messages[-1]["content"]
    
    with st.chat_message("assistant"):
        activity_container = st.empty()
        response_container = st.empty()
        
        with st.spinner("AURA Agent is thinking..."):
            # Run LangGraph Agent
            agent_result = run_aura_agent(latest_user_message, st.session_state.messages[:-1])
            
            # Display Agent Activity Log
            activities = agent_result.get("activities", [])
            if activities:
                activity_html = "<div class='activity-box'><b>AURA Agent Execution Trail:</b><br>"
                for act in activities:
                    activity_html += f"{act}<br>"
                activity_html += "</div>"
                activity_container.markdown(activity_html, unsafe_allow_html=True)
            
            # Display Final Answer
            final_answer = agent_result.get("final_answer", "")
            response_container.markdown(final_answer)
            
            # Display Sources if available
            sources = agent_result.get("sources", [])
            if sources:
                with st.expander("📚 View Grounded Sources"):
                    for src in sources:
                        st.markdown(f"📄 **{src['source']}** — Page {src['page']} *(Relevance: {src['score']})*")
                        
            # Save Assistant State & Rerun to lock in UI state
            st.session_state.messages.append({
                "role": "assistant",
                "content": final_answer,
                "sources": sources
            })
            st.session_state.last_sources = sources
            st.rerun()

# --- RESEARCH ACTION BAR (PHASE 6) ---
st.divider()
st.markdown("### ⚡ Quick Research Actions")

col_a1, col_a2 = st.columns(2)

with col_a1:
    if st.button("💡 Suggest Research Gaps & Directions", use_container_width=True):
        gap_query = "Based on the uploaded research papers, suggest three potential underexplored research gaps and proposed directions."
        st.session_state.messages.append({"role": "user", "content": gap_query})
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