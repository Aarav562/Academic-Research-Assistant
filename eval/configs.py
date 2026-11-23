"""Experiment definitions.

E0 reproduces the app exactly as it was before this work. Each later step tries
its variants on top of the best configuration so far (greedy forward selection)
and keeps a variant only if it improves the primary retrieval score.
"""
from rag.settings import RAGSettings

BASELINE = RAGSettings()  # dataclass defaults == original app behaviour

# (step id, description, [(variant suffix, changes), ...])
STEPS = [
    ("E1", "Text cleaning", [("", {"clean_text": True})]),
    ("E2", "Embedding task prefixes", [("", {"embed_prefixes": True})]),
    ("E3", "Chunk size / overlap", [
        ("a", {"chunk_size": 400, "chunk_overlap": 80}),
        ("b", {"chunk_size": 800, "chunk_overlap": 120}),
        ("c", {"chunk_size": 1500, "chunk_overlap": 200}),
    ]),
    ("E4", "Embedding model", [
        ("a", {"embedding_model": "mxbai-embed-large"}),
        ("b", {"embedding_model": "bge-m3"}),
    ]),
    ("E5", "Search type", [
        ("a", {"search_type": "similarity"}),
        ("b", {"search_type": "mmr", "mmr_lambda": 0.7}),
    ]),
    ("E6", "Hybrid BM25 + dense (RRF)", [("", {"hybrid": True})]),
    ("E7", "Cross-encoder reranking", [("", {"rerank": True})]),
    ("E8", "Contextual chunk headers", [("", {"contextual_headers": True})]),
    ("E9", "Query transformation", [
        ("a", {"query_transform": "multi_query"}),
        ("b", {"query_transform": "hyde"}),
    ]),
    ("E10", "Paper-aware retrieval", [("", {"paper_aware": True})]),
]

MIN_GAIN = 0.005  # minimum primary-score gain required to adopt a variant
