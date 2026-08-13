import shutil
from typing import Dict, Any
from langchain_chroma import Chroma
from rag.embeddings import get_embedding_function
from utils.config import CHROMA_DIR

def get_vectorstore() -> Chroma:
    """Get or initialize Chroma DB instance."""
    embeddings = get_embedding_function()
    return Chroma(
        persist_directory=str(CHROMA_DIR),
        embedding_function=embeddings,
        collection_name="aura_research_papers"
    )

# rag/vectorstore.py

def clear_vectorstore() -> bool:
    """Safely clear Chroma vectorstore contents without hitting Windows file-locking issues."""
    try:
        vs = get_vectorstore()
        collection = vs._collection
        
        # Get all chunk IDs and delete them
        existing_ids = collection.get()['ids']
        if existing_ids:
            collection.delete(ids=existing_ids)
            
        return True
    except Exception as e:
        print(f"Error clearing vectorstore: {e}")
        return False

def get_indexed_stats() -> Dict[str, Any]:
    """Get vector store chunk count and paper statistics."""
    try:
        vs = get_vectorstore()
        collection = vs._collection
        count = collection.count()
        
        # Retrieve metadata to find distinct paper sources
        sources = set()
        if count > 0:
            results = collection.get(include=['metadatas'])
            for meta in results.get('metadatas', []):
                if meta and 'source' in meta:
                    sources.add(meta['source'])
                    
        return {
            "total_chunks": count,
            "distinct_papers": len(sources),
            "paper_names": list(sources)
        }
    except Exception:
        return {"total_chunks": 0, "distinct_papers": 0, "paper_names": []}