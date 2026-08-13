# agents/tools.py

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

def safe_calculator_tool(expression: str) -> Dict[str, Any]:
    """Safely evaluate mathematical expressions without eval()."""
    import ast
    import operator

    operators = {
        ast.Add: operator.add, ast.Sub: operator.sub,
        ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg
    }

    def eval_expr(node):
        if isinstance(node, (ast.Num, ast.Constant)):
            return node.n if hasattr(node, 'n') else node.value
        elif isinstance(node, ast.BinOp):
            return operators[type(node.op)](eval_expr(node.left), eval_expr(node.right))
        elif isinstance(node, ast.UnaryOp):
            return operators[type(node.op)](eval_expr(node.operand))
        raise TypeError(f"Unsupported node: {type(node)}")

    try:
        clean_expr = expression.replace("=", "").replace("x", "*").replace("÷", "/").strip()
        parsed = ast.parse(clean_expr, mode='eval')
        result = eval_expr(parsed.body)
        return {
            "tool_name": "calculator",
            "result": f"Result of `{clean_expr}` = **{result}**",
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