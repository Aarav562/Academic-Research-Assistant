"""Runs a RAGSettings configuration end-to-end using the app's own rag/ code."""
import time
from typing import Any, Dict, List

from agents.prompts import build_answer_prompt
from eval import CHROMA_EVAL_DIR, GENERATOR_MODEL, PAPERS_DIR
from eval.llm import CachedLLM
from rag.ingest import build_chunks, index_chunks
from rag.retriever import Retriever
from rag.settings import RAGSettings
from rag.vectorstore import get_vectorstore


def paper_files() -> List:
    files = sorted(PAPERS_DIR.glob("*.pdf"))
    if not files:
        raise SystemExit("No papers found. Run: python -m eval.download_papers")
    return files


def ensure_index(settings: RAGSettings, verbose: bool = True):
    """Return a Chroma store for these ingestion settings, building it once and caching it on disk."""
    vs = get_vectorstore(settings, persist_dir=CHROMA_EVAL_DIR, collection_name=f"eval_{settings.ingest_key()}")
    chunks = []
    for f in paper_files():
        chunks.extend(build_chunks(f.read_bytes(), f.name, settings))
    if vs._collection.count() != len(chunks):  # empty, or left incomplete by an interrupted run
        t0 = time.perf_counter()
        index_chunks(chunks, vs)
        if verbose:
            print(f"    indexed {len(chunks)} chunks in {time.perf_counter() - t0:.0f}s "
                  f"[{settings.embedding_model}, {settings.chunk_size}/{settings.chunk_overlap}, "
                  f"clean={settings.clean_text}, prefixes={settings.embed_prefixes}, headers={settings.contextual_headers}]")
    return vs


class EvalPipeline:
    def __init__(self, settings: RAGSettings):
        self.settings = settings
        self.vs = ensure_index(settings)
        # Query transforms and answers use the app's generator model, deterministically.
        self.gen_llm = CachedLLM(GENERATOR_MODEL)
        self.retriever = Retriever(settings, self.vs, llm_call=self.gen_llm)

    def retrieve(self, question: str) -> Dict[str, Any]:
        self.gen_llm.reset_meters()
        t0 = time.perf_counter()
        chunks = self.retriever.retrieve(question)
        wall = time.perf_counter() - t0
        latency = wall - self.gen_llm.real_seconds + self.gen_llm.virtual_seconds
        return {
            "chunks": chunks,
            "retrieval_latency": latency,
            "transform_tokens": self.gen_llm.prompt_tokens + self.gen_llm.output_tokens,
        }

    def generate(self, question: str, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.gen_llm.reset_meters()
        prompt = build_answer_prompt(question, chunks, [], style=self.settings.prompt_style)
        answer = self.gen_llm(prompt)
        return {
            "answer": answer,
            "generation_latency": self.gen_llm.virtual_seconds,
            "prompt_tokens": self.gen_llm.prompt_tokens,
            "output_tokens": self.gen_llm.output_tokens,
        }
