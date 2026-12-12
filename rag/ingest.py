from typing import List, Optional

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag.settings import RAGSettings
from rag.text_processing import load_pdf_pages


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
