import streamlit as st
import os
from rag.ingest import process_and_index_pdfs
from rag.vectorstore import clear_vectorstore, get_indexed_stats
from agents.agent import run_aura_agent
from utils.config import GOOGLE_API_KEY
from utils.helpers import load_research_ideas, save_research_idea, delete_research_idea

# Set Page Config
st.set_page_config(
    page_title="AURA — Academic Voice Research Assistant",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling (Academic / AI Dark Modern Theme)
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
        color: #6c757d;
        margin-bottom: 20px;
    }
    .activity-box {
        background-color: #f8f9fa;
        border-left: 4px solid #1E88E5;
        padding: 10px 15px;
        border-radius: 4px;
        margin-bottom: 15px;
        font-size: 0.9rem;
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
        background-color: #ffffff;
        border: 1px solid #e0e0e0;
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
    if GOOGLE_API_KEY:
        st.success("LLM Connected (Gemini 2.5 Flash)")
    else:
        st.error("Missing GOOGLE_API_KEY in .env")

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

st.markdown("<div class='main-header'>🔬 AURA</div>", unsafe_allow_html=True)
st.markdown("<div class='sub-header'>Academic Voice Research Assistant — Intelligent Literature Synthesis & RAG</div>", unsafe_allow_html=True)

# Display Chat Messages
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        
        if "sources" in message and message["sources"]:
            with st.expander("📚 View Grounded Sources"):
                for src in message["sources"]:
                    st.markdown(f"📄 **{src['source']}** — Page {src['page']} *(Relevance: {src['score']})*")

# Chat Input & Processing
if user_input := st.chat_input("Ask a research question, compare papers, or request calculations..."):
    
    # Render User Message
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    # Render Assistant Response
    with st.chat_message("assistant"):
        activity_container = st.empty()
        response_container = st.empty()
        
        with st.spinner("AURA Agent is thinking..."):
            # Run LangGraph Agent
            agent_result = run_aura_agent(user_input, st.session_state.messages[:-1])
            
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
                        
            # Save Assistant State
            st.session_state.messages.append({
                "role": "assistant",
                "content": final_answer,
                "sources": sources
            })
            st.session_state.last_sources = sources

# --- RESEARCH ACTION BAR (PHASE 6) ---
st.divider()
st.markdown("### ⚡ Quick Research Actions")

col_a1, col_a2 = st.columns(2)

with col_a1:
    if st.button("💡 Suggest Research Gaps & Directions", use_container_width=True):
        gap_query = "Based on the uploaded research papers, suggest three potential underexplored research gaps and proposed directions."
        
        # Inject user action into chat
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