import ast
import operator
from typing import Dict, Any
from rag.retriever import retrieve_documents
from utils.config import TAVILY_API_KEY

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
    # Allowed math operations
    operators = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
        ast.USub: operator.neg
    }

    def eval_expr(node):
        if isinstance(node, ast.Num):  # Number
            return node.n
        elif isinstance(node, ast.Constant): # Numeric constant
            return node.value
        elif isinstance(node, ast.BinOp): # Binary operator
            return operators[type(node.op)](eval_expr(node.left), eval_expr(node.right))
        elif isinstance(node, ast.UnaryOp): # Unary operator
            return operators[type(node.op)](eval_expr(node.operand))
        else:
            raise TypeError(f"Unsupported node: {type(node)}")

    try:
        # Clean expression string
        clean_expr = expression.replace("=", "").replace("x", "*").replace("÷", "/").strip()
        parsed = ast.parse(clean_expr, mode='eval')
        result = eval_expr(parsed.body)
        return {
            "tool_name": "calculator",
            "result": f"Result of `{clean_expr}` = **{result}**",
            "success": True
        }
    except Exception as e:
        return {
            "tool_name": "calculator",
            "result": f"Could not calculate expression '{expression}': {str(e)}",
            "success": False
        }

def web_search_tool(query: str) -> Dict[str, Any]:
    """Web search tool using Tavily API with DuckDuckGo fallback."""
    
    # 1. Try Tavily AI Search (High Quality for Research)
    if TAVILY_API_KEY:
        try:
            from tavily import TavilyClient
            tavily = TavilyClient(api_key=TAVILY_API_KEY)
            
            # Execute advanced search
            response = tavily.search(query=query, search_depth="advanced", max_results=4)
            results = response.get("results", [])
            
            formatted_snippets = []
            for r in results:
                title = r.get("title", "Web Source")
                content = r.get("content", "")
                url = r.get("url", "")
                formatted_snippets.append(f"• **{title}**: {content} ({url})")
                
            return {
                "tool_name": "web_search (Tavily AI)",
                "result": "\n".join(formatted_snippets) if formatted_snippets else "No web results found via Tavily.",
                "success": True
            }
        except Exception as e:
            print(f"[Tavily Search Error] {e}. Falling back to DuckDuckGo...")

    # 2. Fallback to DuckDuckGo Search
    try:
        from duckduckgo_search import DDGS
        ddgs = DDGS()
        results = list(ddgs.text(query, max_results=4))
        
        formatted_snippets = []
        for r in results:
            formatted_snippets.append(f"• **{r.get('title')}**: {r.get('body')} ({r.get('href')})")
            
        return {
            "tool_name": "web_search (DuckDuckGo)",
            "result": "\n".join(formatted_snippets) if formatted_snippets else "No web results found.",
            "success": True
        }
    except Exception as e:
        return {
            "tool_name": "web_search",
            "result": f"Web search tool encountered an error: {str(e)}",
            "success": False
        }