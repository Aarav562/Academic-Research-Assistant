import os
from typing import Any, Dict, List, Optional, Tuple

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


def build_chunks(data: bytes, filename: str, settings: RAGSettings,
                 paper_id: Optional[str] = None, owner_id: Optional[str] = None) -> List[Document]:
    """Turn one PDF into retrieval-ready chunks according to ``settings``.

    With ``paper_id`` the chunk IDs are built from it instead of the filename, so they stay
    the same across re-indexing and never clash between two files that share a name.
    """
    title, pages = load_pdf_pages(data, filename, clean=settings.clean_text)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        add_start_index=True,
    )

    ownership = {k: v for k, v in (("paper_id", paper_id), ("owner_id", owner_id)) if v}
    chunks: List[Document] = []
    carry_section = ""
    for page in pages:
        page_doc = Document(page_content=page["text"], metadata={"source": filename, "page": page["page"]})
        for i, chunk in enumerate(splitter.split_documents([page_doc])):
            section = _section_at(page["headings"], chunk.metadata.get("start_index", 0), carry_section)
            chunk.metadata.update(
                {
                    "chunk_id": f"{paper_id or filename}_p{page['page']}_c{i}",
                    "title": title,
                    "section": section,
                    **ownership,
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


def index_chunks(chunks: List[Document], vectorstore: Chroma, batch_size: int = 256,
                 paper_key: str = "source") -> None:
    """Upsert chunks, replacing any previous version of the same papers.

    ``paper_key`` is the metadata field that identifies a paper.

    Everything is embedded before the store is touched, so if Ollama fails the previous
    version of each paper stays searchable.
    """
    collection = vectorstore._collection
    batches = [chunks[start : start + batch_size] for start in range(0, len(chunks), batch_size)]
    vectors = [vectorstore.embeddings.embed_documents([c.page_content for c in batch]) for batch in batches]

    new_ids = {c.metadata["chunk_id"] for c in chunks}
    stale = []
    for paper in {c.metadata[paper_key] for c in chunks}:
        stale += [cid for cid in collection.get(where={paper_key: paper}, include=[])["ids"] if cid not in new_ids]

    for batch, embeddings in zip(batches, vectors):
        collection.upsert(
            ids=[c.metadata["chunk_id"] for c in batch],
            embeddings=embeddings,
            documents=[c.page_content for c in batch],
            metadatas=[c.metadata for c in batch],
        )
    for start in range(0, len(stale), batch_size):
        collection.delete(ids=stale[start : start + batch_size])


def _unique_uploads(uploaded_files) -> List[Tuple[str, bytes]]:
    """(filename, data) per upload: exact duplicates dropped, different files sharing a name renamed."""
    files = []
    for f in uploaded_files:
        f.seek(0)  # the same upload may already have been read by an earlier attempt
        files.append((getattr(f, "name", "uploaded_document.pdf"), f.read()))
    original_names = {name for name, _ in files}
    seen: Dict[str, bytes] = {}
    for name, data in files:
        stem, ext = os.path.splitext(name)
        candidate, n = name, 1
        while (candidate in seen and seen[candidate] != data) or (n > 1 and candidate in original_names):
            n += 1
            candidate = f"{stem} ({n}){ext}"
        seen[candidate] = data
    return list(seen.items())


def process_and_index_pdfs(uploaded_files, settings: Optional[RAGSettings] = None) -> Dict[str, Any]:
    """Process uploaded PDF files and index them into ChromaDB.

    Files that cannot be read are reported in ``failed_files`` and do not stop the others.
    """
    settings = settings or app_settings()
    all_chunks: List[Document] = []
    processed_files = []
    failed_files = []

    for filename, data in _unique_uploads(uploaded_files):
        try:
            chunks = build_chunks(data, filename, settings)
        except Exception as e:
            print(f"Error reading {filename}: {e}")
            failed_files.append({"file": filename, "reason": "not a readable PDF (damaged, empty or password-protected)"})
            continue
        if not chunks:
            failed_files.append({"file": filename, "reason": "no text found (it may be a scanned document)"})
            continue
        processed_files.append(filename)
        all_chunks.extend(chunks)

    if all_chunks:
        index_chunks(all_chunks, get_vectorstore(settings))
        from rag.retriever import invalidate_caches

        invalidate_caches()

    return {"processed_files": processed_files, "failed_files": failed_files, "total_chunks": len(all_chunks)}
