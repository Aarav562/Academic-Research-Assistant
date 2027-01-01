import json
import math
import re
import time
from typing import Callable, Dict, Any, List, Optional, Tuple
from langgraph.graph import StateGraph, END
from agents.state import AgentState
from agents.prompts import (PLANNER_PROMPT, CONDENSE_QUESTION_PROMPT, RESEARCH_QUERY_PROMPT,
                            build_answer_prompt)
from agents.tools import search_research_papers_tool, safe_calculator_tool, web_search_tool, numbers_in
from agents import verify
from utils.config import CHECK_ANSWERS, CHECK_MODEL, CHECK_RATE_LIMIT_WAIT, PROMPT_STYLE, WEAK_SEARCH_SCORE
from utils import config, trace
from utils.llm import ModelBusy, get_llm, stream_into
from utils.untrusted import UNTRUSTED_RULE, untrusted, without_tags

HISTORY_TURNS = 6           # messages of history used for follow-up resolution and answering
HISTORY_CHARS = 600         # per-message cap when condensing (long answers only need their gist)

# The answer already tells the reader the papers don't cover the question, so it needn't be said twice.
_SAYS_NOT_FOUND = re.compile(r"(couldn.t|could not|can.?t|cannot|unable to|did not|didn.t) (be )?f(i|ou)nd", re.IGNORECASE)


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


def _numbers_from(expression: str, query: str) -> bool:
    """True if ``expression`` is built from the question's own numbers.

    Small models sometimes copy an example or drop an operand, so every number in the
    question has to be used, and nothing else may appear except percentages of those
    numbers (5% -> 1.05), the constants of common formulas, and how many numbers there
    are (for averages).
    """
    used, asked = set(numbers_in(expression)), set(numbers_in(query))
    if not used or not asked:
        return False
    forms = {n: {n, n / 100, 1 + n / 100, 1 - n / 100} for n in asked}
    allowed = set().union(*forms.values()) | {0.5, 1.0, 2.0, 3.0, 100.0, float(len(numbers_in(query)))}

    def has(value, pool):
        return any(math.isclose(value, p, abs_tol=1e-9) for p in pool)

    return all(has(u, allowed) for u in used) and all(any(has(f, used) for f in forms[n]) for n in asked)


TOOLS = ("search_research_papers", "calculator", "web_search", "direct_llm")


def _parse_plan(content: str) -> Dict[str, Any]:
    """Read the planner's JSON, or recover the chosen tool if the JSON around it is malformed."""
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
    try:
        plan = json.loads(content)
    except json.JSONDecodeError:
        plan = None
    if not isinstance(plan, dict):
        match = re.search(r'"tool"\s*:\s*"(\w+)"', content)
        plan = {"tool": match.group(1)} if match else {}
    if plan.get("tool") not in TOOLS:
        plan["tool"] = "direct_llm"
    return plan


# "both papers", "the two papers", "all my uploaded papers", "each paper"
_ALL_PAPERS = re.compile(
    r"\b(?:(?:both|all|these|those|the|my)(?: of)?(?: (?:the|my|these|those|two|three|four|uploaded|selected|research))* papers"
    r"|(?:each|every) paper)\b", re.IGNORECASE)
MAX_NAMED_PAPERS = 4


def _name_papers(query: str, library: List[str]) -> str:
    """Spell out which papers "both papers" means, so that each of them is searched."""
    if not 2 <= len(library) <= MAX_NAMED_PAPERS:
        return query
    names = ", ".join(library[:-1]) + f" and {library[-1]}"
    return _ALL_PAPERS.sub(lambda _: names, query, count=1)


def contextualize_node(state: AgentState) -> Dict[str, Any]:
    """Turns a follow-up ("What are its limitations?") into a standalone query.

    The planner and the tools only see this resolved query, so retrieval searches
    for the paper/method the user means instead of the literal word "its".
    """
    query = state["query"]
    messages = state.get("messages", [])
    named = _name_papers(query, state.get("library") or [])
    if named != query or not messages:
        return {"search_query": named}

    prompt = CONDENSE_QUESTION_PROMPT.format(history=_format_history(messages), query=query)
    try:
        rewritten = _clean_rewrite(get_llm(temperature=0).invoke(prompt).content, query)
    except Exception:
        rewritten = query

    # Small models sometimes hand back an earlier question instead of rewriting this one.
    asked_before = {str(m.get("content", "")).strip().lower() for m in messages if m.get("role") == "user"}
    if rewritten.strip().lower() in asked_before | {query.strip().lower()}:
        return {"search_query": query}
    return {
        "search_query": rewritten,
        "activities": [f"✓ Resolved follow-up using conversation history: \"{rewritten}\""],
    }


def planner_node(state: AgentState) -> Dict[str, Any]:
    """Analyzes query and selects the best tool."""
    # Without JSON mode, small models often close the object early and leave "expression"
    # outside it, which used to send paper questions to direct_llm.
    llm = get_llm(json_mode=True)
    user_query = state.get("search_query") or state["query"]

    library = ""
    if state.get("library"):
        library = (f"\n\n{UNTRUSTED_RULE}\n\nThe user has uploaded these papers. Choose `search_research_papers` for "
                   "any question they might answer:\n" + untrusted("\n".join(f"- {title}" for title in state["library"][:20])))
    prompt = f"{PLANNER_PROMPT}{library}\n\nUser Question: {user_query}"

    expression = ""
    try:
        response = llm.invoke(prompt)
        plan = _parse_plan(response.content)
        selected_tool = plan["tool"]
        reasoning = plan.get("reasoning", "Routing request.")
        expression = str(plan.get("expression") or "").strip()
    except ModelBusy:
        raise  # answering without the model isn't possible either; the reader is told why
    except Exception:
        selected_tool = "direct_llm"
        reasoning = "Defaulting to direct conversation."

    return {
        "selected_tool": selected_tool,
        "tool_reasoning": reasoning,
        "calc_expression": expression,
        "activities": [f"✓ Understood question: Classified task as `{selected_tool}`"]
    }

def _best(passages: List[Dict[str, Any]]) -> float:
    return max((float(p.get("metadata", {}).get("score") or 0) for p in passages), default=0.0)


def _search_papers(state: AgentState, query: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Search the papers. If nothing relevant turns up, word the query again once and search again.

    Only with the reranker: its scores say how well a passage answers the question, while the fused
    ranks used without it don't. When neither search finds anything relevant, no passages are returned,
    so the answer says the papers don't cover the question instead of being written from unrelated text.
    """
    def retrieve(q: str) -> List[Dict[str, Any]]:
        started = time.monotonic()
        found = state["retrieve"](q)
        trace.search(q, found, time.monotonic() - started)
        return found

    passages = retrieve(query)
    if not config.USE_RERANKER or _best(passages) >= WEAK_SEARCH_SCORE:
        return passages, [f"✓ Searched vector store: Retrieved {len(passages)} relevant passages"]

    steps = []
    library = "\n".join(f"- {t}" for t in (state.get("library") or [])[:20]) or "- (titles unknown)"
    try:
        reworded = get_llm(temperature=0).invoke(RESEARCH_QUERY_PROMPT.format(
            rule=UNTRUSTED_RULE, library=untrusted(library), query=query)).content
        reworded = " ".join(reworded.strip().strip('"').split())[:300]
    except ModelBusy:
        raise
    except Exception:
        reworded = ""
    if reworded and reworded.lower() != query.lower():
        again = retrieve(reworded)
        steps.append(f"↻ Searched again as: \"{reworded}\"")
        if _best(again) > _best(passages):
            passages = again
    if _best(passages) >= WEAK_SEARCH_SCORE:
        return passages, steps + [f"✓ Searched vector store: Retrieved {len(passages)} relevant passages"]
    return [], steps + ["⚠ No passage in the papers matches this question"]


def tool_execution_node(state: AgentState) -> Dict[str, Any]:
    """Executes the chosen agent tool and captures sources."""
    tool = state["selected_tool"]
    query = state.get("search_query") or state["query"]

    retrieved_docs = []
    sources = []
    activity_msg = ""
    final_answer = ""

    if tool == "search_research_papers":
        if state.get("retrieve"):
            retrieved_docs, steps = _search_papers(state, query)
            sources = [doc["metadata"] for doc in retrieved_docs]
            activity_msg = steps
        else:
            res = search_research_papers_tool(query)
            retrieved_docs = res["chunks"]
            sources = res["sources"]
            activity_msg = f"✓ Searched vector store: Retrieved {len(retrieved_docs)} relevant passages"

    elif tool == "calculator":
        # Parsing the question is exact but only handles phrasings it fully understands; for
        # anything else use the planner's expression, if it is built from the question's numbers.
        res = safe_calculator_tool(query)
        expression = state.get("calc_expression", "")
        if not res["success"] and _numbers_from(expression, query):
            res = safe_calculator_tool(expression)
        retrieved_docs = [{"content": res["result"], "metadata": {}}]
        sources = []
        final_answer = res["result"] if res["success"] else ""  # exact already; rephrasing only adds mistakes
        activity_msg = ("✓ Executed mathematical calculation tool" if res["success"]
                        else "⚠ Calculator could not find a valid expression")

    elif tool == "web_search":
        res = web_search_tool(query)
        retrieved_docs = [{"content": res["result"], "metadata": {}}]
        sources = res.get("sources", [])
        activity_msg = (f"✓ Executed web search tool: Retrieved {len(sources)} web sources" if sources
                        else "⚠ Web search returned no results")

    else:
        activity_msg = "✓ Formulating direct response"

    return {
        "retrieved_documents": retrieved_docs,
        "sources": sources,
        "final_answer": final_answer,
        "activities": activity_msg if isinstance(activity_msg, list) else [activity_msg]
    }

def response_generator_node(state: AgentState) -> Dict[str, Any]:
    """Synthesizes final response using LLM and context."""
    if state.get("final_answer"):
        return {"activities": []}
    llm = get_llm()
    query = state["query"]
    messages = state.get("messages", [])
    retrieved_docs = state.get("retrieved_documents", [])
    tool = state["selected_tool"]

    # Numbered citations only make sense for passages from the papers.
    style = {"web_search": "web", "direct_llm": "direct", "search_research_papers": PROMPT_STYLE}.get(tool, "baseline")
    prompt = build_answer_prompt(query, retrieved_docs, messages, style=style)

    on_draft = state.get("on_draft")
    if on_draft:  # the reader sees the answer while it is written
        response = stream_into(llm, prompt, lambda text: on_draft(without_tags(text).strip()))
    else:
        response = llm.invoke(prompt)
    answer = without_tags(response.content).strip()
    if tool == "search_research_papers" and not retrieved_docs and not _SAYS_NOT_FOUND.search(answer[:300]):
        answer = "I searched your uploaded research papers, but couldn't find enough relevant information on this specific topic.\n\n" + answer
    if on_draft:
        on_draft(answer)

    return {
        "final_answer": answer,
        "activities": ["✓ Generated grounded answer"]
    }

def check_node(state: AgentState) -> Dict[str, Any]:
    """Checks that each cited sentence is backed by its passages, rewriting the answer once if not."""
    passages = state.get("retrieved_documents", [])
    if not CHECK_ANSWERS or state["selected_tool"] != "search_research_papers" or not passages:
        return {"activities": []}
    prompt = build_answer_prompt(state["query"], passages, state.get("messages", []), style=PROMPT_STYLE)
    cue = "Answer (with [n] citations):"

    def ask(text: str, schema: Dict[str, Any]) -> str:
        return get_llm(temperature=0, schema=schema, model=CHECK_MODEL, patience=CHECK_RATE_LIMIT_WAIT).invoke(text).content

    def rewrite(note: str) -> str:
        head, _, _ = prompt.rpartition(cue)
        return without_tags(get_llm(patience=CHECK_RATE_LIMIT_WAIT).invoke(f"{head or prompt}\n{note}\n\n{cue}").content)

    answer, checks = verify.check_answer(state["final_answer"], passages, ask, rewrite)
    step = verify.describe(checks)
    return {"final_answer": answer, "checks": checks, "activities": [step] if step else []}


def _timed(name: str, node: Callable[[AgentState], Dict[str, Any]]) -> Callable[[AgentState], Dict[str, Any]]:
    """The node, with its time and the model calls and searches it makes recorded under ``name``."""
    def run(state: AgentState) -> Dict[str, Any]:
        with trace.step(name):
            return node(state)
    run.__name__ = node.__name__
    return run


def build_ara_graph():
    workflow = StateGraph(AgentState)

    workflow.add_node("contextualize", _timed("understand", contextualize_node))
    workflow.add_node("planner", _timed("choose", planner_node))
    workflow.add_node("tool_execution", _timed("tool", tool_execution_node))
    workflow.add_node("response_generator", _timed("write", response_generator_node))
    workflow.add_node("check", _timed("check", check_node))

    workflow.set_entry_point("contextualize")
    workflow.add_edge("contextualize", "planner")
    workflow.add_edge("planner", "tool_execution")
    workflow.add_edge("tool_execution", "response_generator")
    workflow.add_edge("response_generator", "check")
    workflow.add_edge("check", END)

    return workflow.compile()

ara_agent = build_ara_graph()

def run_ara_agent(query: str, conversation_history: list,
                  retrieve: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
                  library: Optional[List[str]] = None,
                  on_activity: Optional[Callable[[List[str]], None]] = None,
                  on_draft: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Answer ``query``. ``on_activity`` is called with the steps so far after each one, and ``on_draft`` with
    the answer so far while it is written. The draft is not the answer: checking the citations comes after."""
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
        "final_answer": "",
        "retrieve": retrieve,
        "library": library or [],
        "checks": None,
        "on_draft": on_draft,
    }

    final_state = initial_state
    for final_state in ara_agent.stream(initial_state, stream_mode="values"):
        if on_activity and final_state["activities"]:
            on_activity(final_state["activities"])
    return final_state
