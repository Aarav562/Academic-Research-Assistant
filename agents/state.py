from typing import TypedDict, List, Dict, Any, Annotated, Callable, Optional
import operator

class AgentState(TypedDict):
    messages: List[Dict[str, str]]
    query: str
    search_query: str        # standalone version of `query` (follow-ups resolved against history)
    selected_tool: str
    calc_expression: str     # arithmetic expression the planner pulled out of the query, if any
    tool_reasoning: str
    retrieved_documents: List[Dict[str, Any]]
    sources: List[Dict[str, Any]]
    activities: Annotated[List[str], operator.add]
    final_answer: str
    retrieve: Optional[Callable[[str], List[Dict[str, Any]]]]  # paper search limited to what the user may see
    library: List[str]       # titles of the papers being searched, so the planner can route to them
    checks: Optional[Dict[str, Any]]  # what checking the citations found (agents/verify.py), or None
    on_draft: Optional[Callable[[str], None]]  # called with the answer so far while it is written
