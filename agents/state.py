from typing import TypedDict, List, Dict, Any, Annotated
import operator

class AgentState(TypedDict):
    messages: List[Dict[str, str]]
    query: str
    selected_tool: str
    tool_reasoning: str
    retrieved_documents: List[Dict[str, Any]]
    sources: List[Dict[str, Any]]
    activities: Annotated[List[str], operator.add]
    final_answer: str