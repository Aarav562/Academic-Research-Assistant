import fitz  # PyMuPDF
from typing import List, Dict, Any
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from rag.vectorstore import get_vectorstore
from utils.config import CHUNK_SIZE, CHUNK_OVERLAP

def extract_text_from_pdf(pdf_file) -> List[Dict[str, Any]]:
    """Extract text page by page using PyMuPDF."""
    pages_data = []
    # Read file stream
    doc = fitz.open(stream=pdf_file.read(), filetype="pdf")
    filename = getattr(pdf_file, "name", "uploaded_document.pdf")
    
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text("text")
        if text.strip():
            pages_data.append({
                "text": text,
                "page": page_num + 1,
                "source": filename
            })
            
    return pages_data

def process_and_index_pdfs(uploaded_files) -> Dict[str, Any]:
    """Process uploaded PDF files and index into ChromaDB."""
    all_documents = []
    processed_files = []
    
    for pdf_file in uploaded_files:
        pages_data = extract_text_from_pdf(pdf_file)
        if not pages_data:
            continue
            
        processed_files.append(pdf_file.name)
        
        # Create langchain documents per page
        page_docs = []
        for pdata in pages_data:
            page_docs.append(Document(
                page_content=pdata["text"],
                metadata={
                    "source": pdata["source"],
                    "page": pdata["page"]
                }
            ))
            
        # Split text into manageable academic chunks
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
            separators=["\n\n", "\n", ". ", " ", ""]
        )
        
        chunks = text_splitter.split_documents(page_docs)
        
        # Attach unique chunk ID to metadata
        for idx, chunk in enumerate(chunks):
            chunk.metadata["chunk_id"] = f"{chunk.metadata['source']}_p{chunk.metadata['page']}_{idx}"
            all_documents.append(chunk)
            
    if all_documents:
        vectorstore = get_vectorstore()
        vectorstore.add_documents(all_documents)
        vectorstore.persist()
        
    return {
        "processed_files": processed_files,
        "total_chunks": len(all_documents)
    }