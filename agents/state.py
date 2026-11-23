from typing import TypedDict, List, Dict, Any, Annotated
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