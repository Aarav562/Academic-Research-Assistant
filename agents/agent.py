import json
import re
from typing import Dict, Any, List
from langchain_ollama import ChatOllama
from langgraph.graph import StateGraph, END
from agents.state import AgentState
from agents.prompts import PLANNER_PROMPT, CONDENSE_QUESTION_PROMPT, build_answer_prompt
from agents.tools import search_research_papers_tool, safe_calculator_tool, web_search_tool
from utils.config import LLM_MODEL, OLLAMA_BASE_URL, PROMPT_STYLE

HISTORY_TURNS = 6           # messages of history used for follow-up resolution and answering
HISTORY_CHARS = 600         # per-message cap when condensing (long answers only need their gist)


def get_llm(temperature: float = 0.2):
    """Returns configured ChatOllama instance."""
    return ChatOllama(
        model=LLM_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=temperature
    )


def _format_history(messages: List[Dict[str, Any]]) -> str:
    lines = []
    for msg in messages[-HISTORY_TURNS:]:
        content = str(msg.get("content", "")).strip()
        if len(content) > HISTORY_CHARS:
            content = content[:HISTORY_CHARS] + " ..."
        lines.append(f"{msg.get('role', 'user').capitalize()}: {content}")
    return "\n".join(lines)


def _clean_rewrite(text: str, original: str) -> str:
    """Take the model's rewrite, or fall back to the original if it looks unusable."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    text = text.splitlines()[0].strip() if text else ""
    text = re.sub(r"^(standalone question|question)\s*:\s*", "", text, flags=re.IGNORECASE)
    text = text.strip().strip('"').strip("'").strip()
    if len(text) < 3 or len(text) > max(300, 4 * len(original)):
        return original
    return text


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _numbers_from(expression: str, query: str) -> bool:
    """True if every number in ``expression`` appears in ``query`` (100 is allowed for percentages)."""
    nums = _NUMBER.findall(expression or "")
    if not nums:
        return False
    in_query = {float(n) for n in _NUMBER.findall((query or "").replace(",", ""))} | {100.0}
    return all(float(n) in in_query for n in nums)


def contextualize_node(state: AgentState) -> Dict[str, Any]:
    """Turns a follow-up ("What are its limitations?") into a standalone query.

    The planner and the tools only see this resolved query, so retrieval searches
    for the paper/method the user means instead of the literal word "its".
    """
    query = state["query"]
    messages = state.get("messages", [])
    if not messages:
        return {"search_query": query}

    prompt = CONDENSE_QUESTION_PROMPT.format(history=_format_history(messages), query=query)
    try:
        rewritten = _clean_rewrite(get_llm(temperature=0).invoke(prompt).content, query)
    except Exception:
        rewritten = query

    if rewritten.strip().lower() == query.strip().lower():
        return {"search_query": query}
    return {
        "search_query": rewritten,
        "activities": [f"✓ Resolved follow-up using conversation history: \"{rewritten}\""],
    }


def planner_node(state: AgentState) -> Dict[str, Any]:
    """Analyzes query and selects the best tool."""
    llm = get_llm()
    user_query = state.get("search_query") or state["query"]

    prompt = f"{PLANNER_PROMPT}\n\nUser Question: {user_query}"

    expression = ""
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
        expression = str(plan.get("expression") or "").strip()
    except Exception:
        selected_tool = "direct_llm"
        reasoning = "Defaulting to direct conversation."

    return {
        "selected_tool": selected_tool,
        "tool_reasoning": reasoning,
        "calc_expression": expression,
        "activities": [f"✓ Understood question: Classified task as `{selected_tool}`"]
    }

def tool_execution_node(state: AgentState) -> Dict[str, Any]:
    """Executes the chosen agent tool and captures sources."""
    tool = state["selected_tool"]
    query = state.get("search_query") or state["query"]

    retrieved_docs = []
    sources = []
    activity_msg = ""

    if tool == "search_research_papers":
        res = search_research_papers_tool(query)
        retrieved_docs = res["chunks"]
        sources = res["sources"]
        activity_msg = f"✓ Searched vector store: Retrieved {len(retrieved_docs)} relevant passages"

    elif tool == "calculator":
        # Prefer the planner's extracted expression, but only if it uses the question's own
        # numbers (small models sometimes copy an example); else parse the question itself.
        expression = state.get("calc_expression", "")
        if not _numbers_from(expression, query):
            expression = ""
        res = safe_calculator_tool(expression)
        if not res["success"]:
            res = safe_calculator_tool(query)
        retrieved_docs = [{"content": res["result"], "metadata": {}}]
        sources = []
        activity_msg = ("✓ Executed mathematical calculation tool" if res["success"]
                        else "⚠ Calculator could not find a valid expression")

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

    workflow.add_node("contextualize", contextualize_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("tool_execution", tool_execution_node)
    workflow.add_node("response_generator", response_generator_node)

    workflow.set_entry_point("contextualize")
    workflow.add_edge("contextualize", "planner")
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
        "search_query": query,
        "selected_tool": "",
        "calc_expression": "",
        "tool_reasoning": "",
        "retrieved_documents": [],
        "sources": [],
        "activities": [],
        "final_answer": ""
    }

    final_state = ara_agent.invoke(initial_state)
    return final_state
