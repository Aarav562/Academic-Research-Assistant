from typing import List, Dict, Any
from rag.vectorstore import get_vectorstore
from utils.config import TOP_K

def retrieve_documents(query: str, top_k: int = TOP_K) -> Dict[str, Any]:
    """Retrieve relevant chunks and format sources."""
    try:
        vectorstore = get_vectorstore()
        results = vectorstore.similarity_search_with_relevance_scores(query, k=top_k)
        
        retrieved_chunks = []
        sources = []
        
        for doc, score in results:
            source_info = {
                "source": doc.metadata.get("source", "Unknown"),
                "page": doc.metadata.get("page", 0),
                "chunk_id": doc.metadata.get("chunk_id", ""),
                "score": round(score, 3)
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