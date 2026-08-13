# rag/retriever.py

from typing import List, Dict, Any
from rag.vectorstore import get_vectorstore

def retrieve_documents(query: str, top_k: int = 8) -> Dict[str, Any]:
    """Retrieve relevant chunks using MMR or higher top_k for paper diversity."""
    try:
        vectorstore = get_vectorstore()
        
        # Use maximal_marginal_relevance_search if supported to diversify documents,
        # or fall back to similarity search with a higher top_k (e.g. 8)
        try:
            docs = vectorstore.max_marginal_relevance_search(query, k=top_k, fetch_k=20)
            results = [(doc, 1.0) for doc in docs]
        except Exception:
            results = vectorstore.similarity_search_with_relevance_scores(query, k=top_k)
        
        retrieved_chunks = []
        sources = []
        
        for item in results:
            doc = item[0] if isinstance(item, tuple) else item
            score = round(item[1], 3) if isinstance(item, tuple) and len(item) > 1 else 1.0
            
            source_info = {
                "source": doc.metadata.get("source", "Unknown"),
                "page": doc.metadata.get("page", 0),
                "chunk_id": doc.metadata.get("chunk_id", ""),
                "score": score
            }
            retrieved_chunks.append({
                "content": doc.page_content,
                "metadata": source_info
            })
            sources.append(source_info)
            
        return {
            "query": query,
            "chunks": retrieved_chunks,
            "sources": sources
        }
    except Exception as e:
        print(f"Error retrieving documents: {e}")
        return {"query": query, "chunks": [], "sources": []}