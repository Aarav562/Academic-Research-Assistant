import json
from typing import Dict, Any
from langchain_ollama import ChatOllama
from langgraph.graph import StateGraph, END
from agents.state import AgentState
from agents.prompts import AURA_SYSTEM_PROMPT, PLANNER_PROMPT
from agents.tools import search_research_papers_tool, safe_calculator_tool, web_search_tool
from utils.config import LLM_MODEL, OLLAMA_BASE_URL

def get_llm():
    """Returns configured ChatOllama instance."""
    return ChatOllama(
        model=LLM_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=0.2
    )

# --- Agent Nodes ---

def planner_node(state: AgentState) -> Dict[str, Any]:
    """Analyzes query and selects the best tool."""
    llm = get_llm()
    user_query = state["query"]
    
    prompt = f"{PLANNER_PROMPT}\n\nUser Question: {user_query}"
    
    try:
        response = llm.invoke(prompt)
        content = response.content.strip()
        # Clean JSON markdown fences if present
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()
            
        plan = json.loads(content)
        selected_tool = plan.get("tool", "direct_llm")
        reasoning = plan.get("reasoning", "Routing request.")
    except Exception:
        selected_tool = "direct_llm"
        reasoning = "Defaulting to direct conversation."
        
    return {
        "selected_tool": selected_tool,
        "tool_reasoning": reasoning,
        "activities": [f"✓ Understood question: Classified task as `{selected_tool}`"]
    }

# agents/agent.py (inside tool_execution_node)

def tool_execution_node(state: AgentState) -> Dict[str, Any]:
    """Executes the chosen agent tool and captures sources."""
    tool = state["selected_tool"]
    query = state["query"]
    
    retrieved_docs = []
    sources = []
    activity_msg = ""
    
    if tool == "search_research_papers":
        res = search_research_papers_tool(query)
        retrieved_docs = res["chunks"]
        sources = res["sources"]
        activity_msg = f"✓ Searched vector store: Retrieved {len(retrieved_docs)} relevant passages"
        
    elif tool == "calculator":
        res = safe_calculator_tool(query)
        retrieved_docs = [{"content": res["result"], "metadata": {}}]
        sources = []
        activity_msg = "✓ Executed mathematical calculation tool"
        
    elif tool == "web_search":
        res = web_search_tool(query)
        retrieved_docs = [{"content": res["result"], "metadata": {}}]
        sources = res.get("sources", [])
        activity_msg = f"✓ Executed web search tool: Retrieved {len(sources)} web sources"
        
    else:
        activity_msg = "✓ Formulating direct response"
        
    return {
        "retrieved_documents": retrieved_docs,
        "sources": sources,
        "activities": [activity_msg]
    }

def response_generator_node(state: AgentState) -> Dict[str, Any]:
    """Synthesizes final response using LLM and context."""
    llm = get_llm()
    query = state["query"]
    messages = state.get("messages", [])
    retrieved_docs = state.get("retrieved_documents", [])
    sources = state.get("sources", [])
    tool = state["selected_tool"]
    
    # Context formulation
    context_str = ""
    if retrieved_docs:
        context_str = "\n\nRetrieved Context Passages:\n"
        for idx, doc in enumerate(retrieved_docs, 1):
            meta = doc.get("metadata", {})
            source = meta.get("source", "Unknown File")
            page = meta.get("page", "N/A")
            context_str += f"--- [Passage {idx} | Source File: {source} | Page: {page}] ---\n{doc['content']}\n\n"
            
    # Conversation History formatting (last 6 turns for memory)
    history_str = ""
    if messages:
        history_str = "\n\nRecent Conversation History:\n"
        for msg in messages[-6:]:
            history_str += f"{msg['role'].capitalize()}: {msg['content']}\n"
            
    prompt = f"""{AURA_SYSTEM_PROMPT}

{history_str}

{context_str}

User Question: {query}

Provide a comprehensive, accurate, and structured answer:"""

    response = llm.invoke(prompt)
    answer = response.content.strip()
    
    # Notice if RAG was requested but no documents were found
    if tool == "search_research_papers" and not retrieved_docs:
        answer = "I searched your uploaded research papers, but couldn't find enough relevant information on this specific topic.\n\n" + answer
        
    return {
        "final_answer": answer,
        "activities": ["✓ Generated grounded answer"]
    }

# --- LangGraph Workflow Construction ---

def build_aura_graph():
    workflow = StateGraph(AgentState)
    
    workflow.add_node("planner", planner_node)
    workflow.add_node("tool_execution", tool_execution_node)
    workflow.add_node("response_generator", response_generator_node)
    
    workflow.set_entry_point("planner")
    workflow.add_edge("planner", "tool_execution")
    workflow.add_edge("tool_execution", "response_generator")
    workflow.add_edge("response_generator", END)
    
    return workflow.compile()

# Instantiated Agent Executable
aura_agent = build_aura_graph()

def run_aura_agent(query: str, conversation_history: list) -> Dict[str, Any]:
    """Runner wrapper for invocation from Streamlit."""
    initial_state = {
        "messages": conversation_history,
        "query": query,
        "selected_tool": "",
        "tool_reasoning": "",
        "retrieved_documents": [],
        "sources": [],
        "activities": [],
        "final_answer": ""
    }
    
    final_state = aura_agent.invoke(initial_state)
    return final_state