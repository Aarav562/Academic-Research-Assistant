import ast
import operator
import re
from typing import Dict, Any
from utils.config import TAVILY_API_KEY
from rag.retriever import retrieve_documents

def search_research_papers_tool(query: str) -> Dict[str, Any]:
    """RAG tool for ChromaDB research paper retrieval."""
    res = retrieve_documents(query)
    return {
        "tool_name": "search_research_papers",
        "chunks": res["chunks"],
        "sources": res["sources"]
    }

_WORD_OPS = [
    (r"\bto the power of\b", "**"), (r"\braised to\b", "**"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"),
    (r"\bmultiplied by\b", "*"), (r"\btimes\b", "*"), (r"\bdivided by\b", "/"),
    (r"\bplus\b", "+"), (r"\bminus\b", "-"),
]
_MATH_RUN = re.compile(r"[\d.\s+\-*/()]+")
_MAX_EXPONENT = 1000


def extract_expression(text: str) -> str:
    """Pull the arithmetic expression out of a natural-language request.

    "What is 25 x 4 plus 3?" -> "25 * 4 + 3". Only digits, + - * / ** and
    parentheses survive, so words containing an "x" are never mangled.
    """
    expr = (text or "").lower()
    expr = expr.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    for pattern, op in _WORD_OPS:
        expr = re.sub(pattern, f" {op} ", expr)
    expr = re.sub(r"(?<=[\d)])\s*x\s*(?=[\d(])", " * ", expr)  # "25 x 4" / "25x4", not "explain"
    expr = re.sub(r"(?<=\d),(?=\d{3}\b)", "", expr)              # thousands separators: 1,000 -> 1000

    # Only runs that contain a real operation count: a lone number ("25" from "25% of 80")
    # would otherwise be reported as the answer.
    runs = [re.sub(r"\s+", " ", r).strip(" .") for r in _MATH_RUN.findall(expr)]
    runs = [r for r in runs if re.search(r"[\d)]\s*(\*\*|//|[+\-*/])\s*[-\d(.]", r)]
    return max(runs, key=len) if runs else ""


def _evaluate(expression: str):
    operators = {
        ast.Add: operator.add, ast.Sub: operator.sub,
        ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos,
    }

    def eval_node(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in operators:
            left, right = eval_node(node.left), eval_node(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXPONENT:
                raise ValueError("exponent too large")
            return operators[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in operators:
            return operators[type(node.op)](eval_node(node.operand))
        raise TypeError(f"Unsupported expression element: {type(node).__name__}")

    return eval_node(ast.parse(expression, mode="eval").body)


def _format_number(value) -> str:
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        if abs(value) >= 1e15 or abs(value) < 1e-6:
            return f"{value:.6g}"
        return f"{round(value, 10):,}"
    return f"{value:,}" if abs(value) < 10 ** 30 else str(value)


def safe_calculator_tool(expression: str) -> Dict[str, Any]:
    """Safely evaluate a math expression (or a question containing one) without eval()."""
    clean_expr = extract_expression(expression)
    try:
        if not clean_expr:
            raise ValueError("no arithmetic expression found")
        result = _evaluate(clean_expr)
        return {
            "tool_name": "calculator",
            "result": f"Result of `{clean_expr}` = **{_format_number(result)}**",
            "sources": [],
            "success": True
        }
    except Exception as e:
        return {
            "tool_name": "calculator",
            "result": f"Could not calculate expression '{expression}': {str(e)}",
            "sources": [],
            "success": False
        }

def web_search_tool(query: str) -> Dict[str, Any]:
    """Web search tool returning structured sources for citations."""
    sources = []
    formatted_snippets = []

    # 1. Tavily AI Search
    if TAVILY_API_KEY:
        try:
            from tavily import TavilyClient
            tavily = TavilyClient(api_key=TAVILY_API_KEY)
            response = tavily.search(query=query, search_depth="advanced", max_results=4)
            results = response.get("results", [])
            
            for r in results:
                title = r.get("title", "Web Source")
                url = r.get("url", "")
                content = r.get("content", "")
                formatted_snippets.append(f"• **{title}**: {content} ({url})")
                sources.append({
                    "source": title,
                    "page": "Web",
                    "score": 1.0,
                    "url": url
                })
                
            return {
                "tool_name": "web_search (Tavily AI)",
                "result": "\n".join(formatted_snippets) if formatted_snippets else "No web results found via Tavily.",
                "sources": sources,
                "success": True
            }
        except Exception as e:
            print(f"[Tavily Search Error] {e}. Falling back to DuckDuckGo...")

    # 2. DuckDuckGo Fallback
    try:
        from duckduckgo_search import DDGS
        ddgs = DDGS()
        results = list(ddgs.text(query, max_results=4))
        
        for r in results:
            title = r.get("title", "Web Source")
            url = r.get("href", "")
            body = r.get("body", "")
            formatted_snippets.append(f"• **{title}**: {body} ({url})")
            sources.append({
                "source": title,
                "page": "Web",
                "score": 1.0,
                "url": url
            })
            
        return {
            "tool_name": "web_search (DuckDuckGo)",
            "result": "\n".join(formatted_snippets) if formatted_snippets else "No web results found.",
            "sources": sources,
            "success": True
        }
    except Exception as e:
        return {
            "tool_name": "web_search",
            "result": f"Web search tool error: {str(e)}",
            "sources": [],
            "success": False
        }