import time
from typing import Any, Dict, List, Optional

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag.settings import RAGSettings, app_settings
from rag.text_processing import load_pdf_pages
from rag.vectorstore import get_vectorstore


def extract_text_from_pdf(pdf_file, clean: bool = False) -> List[Dict[str, Any]]:
    """Extract text page by page using PyMuPDF (kept for backwards compatibility)."""
    filename = getattr(pdf_file, "name", "uploaded_document.pdf")
    _, pages = load_pdf_pages(pdf_file.read(), filename, clean=clean)
    return pages


def _section_at(headings, offset: int, carry: str) -> str:
    section = carry
    for pos, heading in headings:
        if pos <= offset:
            section = heading
        else:
            break
    return section


def build_chunks(data: bytes, filename: str, settings: RAGSettings) -> List[Document]:
    """Turn one PDF into retrieval-ready chunks according to ``settings``."""
    title, pages = load_pdf_pages(data, filename, clean=settings.clean_text)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        add_start_index=True,
    )

    chunks: List[Document] = []
    carry_section = ""
    for page in pages:
        page_doc = Document(page_content=page["text"], metadata={"source": filename, "page": page["page"]})
        for i, chunk in enumerate(splitter.split_documents([page_doc])):
            section = _section_at(page["headings"], chunk.metadata.get("start_index", 0), carry_section)
            chunk.metadata.update(
                {
                    "chunk_id": f"{filename}_p{page['page']}_c{i}",
                    "title": title,
                    "section": section,
                }
            )
            chunk.metadata.pop("start_index", None)
            if settings.contextual_headers:
                header = f"Paper: {title}"
                if section:
                    header += f" | Section: {section}"
                chunk.page_content = f"{header}\n{chunk.page_content}"
            chunks.append(chunk)
        if page["headings"]:
            carry_section = page["headings"][-1][1]
    return chunks


def index_chunks(chunks: List[Document], vectorstore: Chroma, batch_size: int = 256) -> None:
    """Upsert chunks, replacing any previous version of the same papers."""
    collection = vectorstore._collection
    for source in {c.metadata["source"] for c in chunks}:
        collection.delete(where={"source": source})
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        for attempt in range(3):  # Ollama can briefly refuse while swapping models
            try:
                vectorstore.add_documents(batch, ids=[c.metadata["chunk_id"] for c in batch])
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))


def process_and_index_pdfs(uploaded_files, settings: Optional[RAGSettings] = None) -> Dict[str, Any]:
    """Process uploaded PDF files and index them into ChromaDB."""
    settings = settings or app_settings()
    all_chunks: List[Document] = []
    processed_files = []

    for pdf_file in uploaded_files:
        filename = getattr(pdf_file, "name", "uploaded_document.pdf")
        chunks = build_chunks(pdf_file.read(), filename, settings)
        if not chunks:
            continue
        processed_files.append(filename)
        all_chunks.extend(chunks)

    if all_chunks:
        index_chunks(all_chunks, get_vectorstore(settings))
        from rag.retriever import invalidate_caches

        invalidate_caches()

    return {"processed_files": processed_files, "total_chunks": len(all_chunks)}
