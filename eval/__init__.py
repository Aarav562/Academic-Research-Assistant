"""Offline evaluation harness for ARA's RAG pipeline. See README > Evaluation."""
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
PAPERS_DIR = EVAL_DIR / "papers"
RESULTS_DIR = EVAL_DIR / "results"
CACHE_DIR = EVAL_DIR / ".cache"
CHROMA_EVAL_DIR = EVAL_DIR / ".chroma"
TESTSET_PATH = EVAL_DIR / "testset.json"

for _d in (PAPERS_DIR, RESULTS_DIR, CACHE_DIR, CHROMA_EVAL_DIR):
    _d.mkdir(parents=True, exist_ok=True)

GENERATOR_MODEL = "llama3.2"   # the model the app answers with
JUDGE_MODEL = "qwen3:8b"       # test-set author and judge (different family from the generator)
