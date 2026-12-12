import ast
import math
import operator
import re
from typing import Any, Dict, List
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
    (r"\bmultiplied by\b", "*"), (r"\btimes\b", "*"), (r"\bdivided by\b", "/"), (r"\bover\b", "/"),
    (r"\bmod(?:ulo)?\b", "%"), (r"\bplus\b", "+"), (r"\bminus\b", "-"),
]
_NUMBER_WORDS = {w: str(n) for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
# Words that can surround an expression without changing its value.
_FILLER = re.compile(
    r"\b(?:what(?:'s|s| is| are)|how much is|calculate|compute|evaluate|solve|work out|find|tell me|give me|"
    r"can you|could you|please|hey|ara|the|result|value|answer|of|is|equals?(?: to)?)\b"
)
_NUM = r"\d+(?:\.\d+)?"
_NUMBER = re.compile(_NUM)
_EXPRESSION = re.compile(r"(?:sqrt(?=\s*\()|[\d.\s+\-*/%()])+")
_MAX_EXPONENT = 1000


def _normalize_numbers(text: str) -> str:
    """Lower-case, with 1,000 -> 1000 and "three" -> 3 (but not the "five" in "twenty-five")."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", (text or "").lower())
    return re.sub(r"(?<![\w-])[a-z]+(?![\w-])", lambda m: _NUMBER_WORDS.get(m.group(0), m.group(0)), text)


def numbers_in(text: str) -> List[float]:
    """Every number mentioned in ``text``, in order."""
    return [float(n) for n in _NUMBER.findall(_normalize_numbers(text))]


def _mean_or_sum(match) -> str:
    nums = _NUMBER.findall(match.group(2))
    total = f"({' + '.join(nums)})"
    return total if match.group(1) == "sum" else f"({total} / {len(nums)})"


def extract_expression(text: str) -> str:
    """Turn a natural-language request into an arithmetic expression, or "" if unsure.

    "What is 25 x 4 plus 3?" -> "25 * 4 + 3". Every word has to be understood: picking the
    arithmetic out of a longer sentence gives wrong answers, e.g. "log(100) * 2" -> "(100) * 2".
    """
    expr = _normalize_numbers(text)
    expr = expr.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**").replace("’", "'")
    expr = re.sub(rf"\b(average|mean|sum) of ({_NUM}(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+){_NUM})+)", _mean_or_sum, expr)
    expr = re.sub(rf"\bsquare root of\s*({_NUM})", r"sqrt(\1)", expr)
    expr = re.sub(r"\bsquare root of\s*(?=\()", "sqrt", expr)
    expr = re.sub(rf"({_NUM})\s*(?:%|percent)\s*of\s*({_NUM})(?!\d|\.\d|\s*(?:squared|cubed|raised|to the|\*\*))",
                  r"(\1 / 100 * \2)", expr)
    if re.search(r"(?:%|percent)\s*of\b", expr):  # "10% of (...)", "10% of 5 squared": ambiguous here
        return ""
    for pattern, op in _WORD_OPS:
        expr = re.sub(pattern, f" {op} ", expr)
    expr = re.sub(r"(?<=[\d)])\s*x\s*(?=[\d(]|sqrt)", " * ", expr)  # "25 x 4" / "25x4", not "explain"
    expr = _FILLER.sub(" ", expr)
    expr = re.sub(r"\s+", " ", expr).strip(" .?!=:")

    if not _EXPRESSION.fullmatch(expr):
        return ""
    if re.search(r"%\s*(?![\s\d(])", expr):  # "5% - 3" is a percentage, not a modulo
        return ""
    # A lone number is not a calculation.
    has_operation = "sqrt" in expr or re.search(r"[\d)]\s*(\*\*|//|[+\-*/%])\s*[-\d(.]", expr)
    return expr if has_operation else ""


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
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sqrt"
                and len(node.args) == 1 and not node.keywords):
            return math.sqrt(eval_node(node.args[0]))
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
            raise ValueError("could not turn this into an arithmetic expression")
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
        from ddgs import DDGS
        results = list(DDGS().text(query, max_results=4))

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