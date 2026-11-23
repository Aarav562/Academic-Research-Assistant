import json
from typing import Dict, Any
from langchain_ollama import ChatOllama
from langgraph.graph import StateGraph, END
from agents.state import AgentState
from agents.prompts import PLANNER_PROMPT, build_answer_prompt
from agents.tools import search_research_papers_tool, safe_calculator_tool, web_search_tool
from utils.config import LLM_MODEL, OLLAMA_BASE_URL, PROMPT_STYLE

def get_llm():
    """Returns configured ChatOllama instance."""
    return ChatOllama(
        model=LLM_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=0.2
    )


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
    tool = state["selected_tool"]
    
    prompt = build_answer_prompt(query, retrieved_docs, messages, style=PROMPT_STYLE)

    response = llm.invoke(prompt)
    answer = response.content.strip()
    if tool == "search_research_papers" and not retrieved_docs:
        answer = "I searched your uploaded research papers, but couldn't find enough relevant information on this specific topic.\n\n" + answer
        
    return {
        "final_answer": answer,
        "activities": ["✓ Generated grounded answer"]
    }


def build_ara_graph():
    workflow = StateGraph(AgentState)
    
    workflow.add_node("planner", planner_node)
    workflow.add_node("tool_execution", tool_execution_node)
    workflow.add_node("response_generator", response_generator_node)
    
    workflow.set_entry_point("planner")
    workflow.add_edge("planner", "tool_execution")
    workflow.add_edge("tool_execution", "response_generator")
    workflow.add_edge("response_generator", END)
    
    return workflow.compile()

ara_agent = build_ara_graph()

def run_ara_agent(query: str, conversation_history: list) -> Dict[str, Any]:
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
    
    final_state = ara_agent.invoke(initial_state)
    return final_state