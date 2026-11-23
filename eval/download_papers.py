"""Download the fixed evaluation corpus (open-access arXiv papers, pinned versions).

    python -m eval.download_papers
"""
import hashlib
import json
import time

import requests

from eval import PAPERS_DIR

# (filename, arXiv id with pinned version). The file names mimic how users name
# uploads; the first token doubles as the paper's short name.
PAPERS = [
    ("Transformer_AttentionIsAllYouNeed_2017.pdf", "1706.03762v7"),
    ("BERT_2018.pdf", "1810.04805v2"),
    ("SentenceBERT_2019.pdf", "1908.10084v1"),
    ("DPR_DensePassageRetrieval_2020.pdf", "2004.04906v3"),
    ("ColBERT_2020.pdf", "2004.12832v2"),
    ("RAG_RetrievalAugmentedGeneration_2020.pdf", "2005.11401v4"),
    ("LoRA_2021.pdf", "2106.09685v2"),
    ("ReAct_2022.pdf", "2210.03629v3"),
]


def main() -> None:
    manifest = []
    session = requests.Session()
    session.headers["User-Agent"] = "ara-eval/1.0 (research benchmark)"
    for filename, arxiv_id in PAPERS:
        path = PAPERS_DIR / filename
        if not path.exists():
            url = f"https://arxiv.org/pdf/{arxiv_id}"
            print(f"Downloading {arxiv_id} -> {filename}")
            r = session.get(url, timeout=120)
            r.raise_for_status()
            if not r.content.startswith(b"%PDF"):
                raise RuntimeError(f"{url} did not return a PDF")
            path.write_bytes(r.content)
            time.sleep(3)  # be polite to arXiv
        data = path.read_bytes()
        manifest.append({"file": filename, "arxiv_id": arxiv_id, "sha256": hashlib.sha256(data).hexdigest(),
                         "bytes": len(data)})
        print(f"  ok  {filename} ({len(data) // 1024} KB)")
    (PAPERS_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"{len(manifest)} papers ready in {PAPERS_DIR}")


if __name__ == "__main__":
    main()
