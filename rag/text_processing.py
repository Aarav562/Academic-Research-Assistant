"""PDF text extraction and cleaning for academic papers."""
import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Tuple

import pymupdf as fitz

_HEADING_NUMBERED = re.compile(r"^(?:\d+(?:\.\d+)*|[A-H](?:\.\d+)*)\.?\s+([A-Z][^\n]{1,80})$")
_HEADING_NAMED = re.compile(
    r"^(abstract|introduction|background|related work|method(?:s|ology)?|experiments?|results|"
    r"discussion|conclusions?|limitations|acknowledg(?:e)?ments?|references|bibliography|appendix.*)$",
    re.IGNORECASE,
)
_REFERENCES = re.compile(r"^(references|bibliography)$", re.IGNORECASE)
_APPENDIX = re.compile(r"^(appendix\b.*|[A-H](?:\.\d+)?\.?\s+[A-Z][A-Za-z].{0,70})$", re.IGNORECASE)
_PAGE_NUMBER = re.compile(r"^\s*(page\s*)?\d{1,4}\s*$", re.IGNORECASE)
_CHUNK_HEADER = re.compile(r"\APaper: [^\n]*\n")


def passage_text(content: str) -> str:
    """A chunk without the "Paper: ... | Section: ..." line that was added for indexing."""
    return _CHUNK_HEADER.sub("", content).strip()


def _printable(text: str) -> str:
    """Without the control characters that formula fonts leave behind, such as NUL for a bracket."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)


def _is_heading(line: str) -> bool:
    line = line.strip()
    if not line or len(line) > 90 or line.endswith((".", ",", ";", ":")):
        return False
    if _HEADING_NAMED.match(line):
        return True
    m = _HEADING_NUMBERED.match(line)
    if not m:
        return False
    body = m.group(1)
    letters = sum(ch.isalpha() for ch in body)
    return len(body.split()) <= 10 and letters / max(len(body), 1) > 0.7 and not re.search(r"\d", body)


def _join_lines(lines: List[str]) -> str:
    """Join PDF lines into a paragraph, repairing end-of-line hyphenation."""
    out = ""
    for line in (l.strip() for l in lines):
        if not line:
            continue
        if out.endswith("-") and len(out) > 1 and out[-2].isalpha() and line[:1].islower():
            out = out[:-1] + line
        elif out:
            out += " " + line
        else:
            out = line
    return re.sub(r"\s+", " ", out).strip()


def _normalize_for_repeat(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def extract_title(doc: "fitz.Document", fallback: str) -> str:
    title = (doc.metadata or {}).get("title", "") or ""
    if len(title.strip()) > 8 and not title.lower().startswith(("microsoft word", "untitled")):
        return title.strip()
    if len(doc) == 0:
        return fallback
    lines = []  # (y0, max_span_size, text) for horizontal lines on page 1
    for block in doc[0].get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            if tuple(round(x) for x in line.get("dir", (1, 0))) != (1, 0):
                continue  # skip rotated text such as the arXiv side stamp
            spans = [sp for sp in line.get("spans", []) if sp.get("text", "").strip()]
            text = ""
            for j, sp in enumerate(spans):
                gap = sp["bbox"][0] - spans[j - 1]["bbox"][2] if j else 0
                sep = " " if j and gap > 0.15 * sp["size"] and not text.endswith(" ") else ""
                text += sep + sp["text"]
            text = text.strip()
            if text and "arxiv" not in text.lower():
                lines.append((line["bbox"][1], max(sp["size"] for sp in spans), text))
    if not lines:
        return fallback
    lines.sort(key=lambda l: l[0])
    max_size = max(l[1] for l in lines)
    start = next(i for i, l in enumerate(lines) if l[1] >= max_size - 0.5)
    picked = [lines[start]]
    for y, size, text in lines[start + 1 :]:
        # a line's size is its largest glyph, so small-caps title lines still match
        if size >= 0.9 * max_size and y - picked[-1][0] < 3 * max_size:
            picked.append((y, size, text))
        else:
            break
    title = unicodedata.normalize("NFKC", " ".join(p[2] for p in picked))
    title = re.sub(r"(\w)- (\w)", r"\1\2", title)  # re-join words hyphenated across lines
    return re.sub(r"\s+", " ", title).strip()[:200] or fallback


def load_pdf_pages(data: bytes, filename: str, clean: bool = False) -> Tuple[str, List[Dict[str, Any]]]:
    """Extract a PDF into page records.

    Returns ``(title, pages)`` where each page is
    ``{"text", "page", "source", "headings": [(offset, heading), ...]}``.
    ``clean=False`` reproduces the original raw ``page.get_text("text")`` behaviour.
    """
    doc = fitz.open(stream=data, filetype="pdf")
    title = _printable(extract_title(doc, fallback=filename))

    if not clean:
        pages = []
        for i in range(len(doc)):
            text = _printable(doc[i].get_text("text"))
            if text.strip():
                pages.append({"text": text, "page": i + 1, "source": filename, "headings": []})
        return title, pages

    # Pass 1: collect text blocks per page and find repeated headers/footers.
    raw_pages: List[List[List[str]]] = []
    line_counts: Counter = Counter()
    for i in range(len(doc)):
        blocks = []
        for b in doc[i].get_text("blocks"):
            if b[6] != 0:  # image block
                continue
            lines = [l for l in _printable(b[4]).split("\n") if l.strip()]
            if lines:
                blocks.append(lines)
        raw_pages.append(blocks)
        for lines in blocks:
            if len(lines) == 1:
                line_counts[_normalize_for_repeat(lines[0])] += 1
    min_repeats = max(3, int(0.4 * len(doc)))
    repeated = {k for k, v in line_counts.items() if v >= min_repeats and len(doc) >= 4}

    # Pass 2: rebuild clean paragraphs, track headings, drop the reference list.
    pages = []
    in_references = False
    for i, blocks in enumerate(raw_pages):
        paragraphs: List[str] = []
        headings: List[Tuple[int, str]] = []
        offset = 0
        for lines in blocks:
            first = lines[0].strip()
            if len(lines) == 1 and (_PAGE_NUMBER.match(first) or _normalize_for_repeat(first) in repeated):
                continue
            if "arxiv:" in first.lower() and len(lines) <= 2:
                continue
            if len(lines) <= 2 and _is_heading(" ".join(l.strip() for l in lines)):
                heading = _join_lines(lines)
                if _REFERENCES.match(heading):
                    in_references = True
                    continue
                if in_references and _APPENDIX.match(heading):
                    in_references = False
                if in_references:
                    continue
                headings.append((offset, heading))
                paragraphs.append(heading)
                offset += len(heading) + 2
                continue
            if in_references:
                continue
            para = _join_lines(lines)
            if para:
                paragraphs.append(para)
                offset += len(para) + 2
        text = "\n\n".join(paragraphs)
        if text.strip():
            pages.append({"text": text, "page": i + 1, "source": filename, "headings": headings})
    return title, pages


_ARXIV_STAMP = re.compile(r"arXiv:\s*(\d{2})(\d{2})\.(\d{4,5})(?:v\d+)?", re.IGNORECASE)
_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;)\]]")


def extract_bibliography(data: bytes) -> Dict[str, Any]:
    """Page count, plus whatever bibliographic details the file states itself.

    Anything not stated is None. Authors come only from the PDF's own metadata, because
    picking names out of first-page text gets affiliations and footnotes mixed in.
    """
    doc = fitz.open(stream=data, filetype="pdf")
    first_page = doc[0].get_text("text") if len(doc) else ""
    arxiv = _ARXIV_STAMP.search(first_page)
    doi = _DOI.search(first_page)
    authors = re.sub(r"\s+", " ", (doc.metadata or {}).get("author") or "").strip()
    return {
        "page_count": len(doc),
        "authors": authors or None,
        "year": 2000 + int(arxiv.group(1)) if arxiv else None,
        "doi": doi.group(0) if doi else None,
        "arxiv_id": f"{arxiv.group(1)}{arxiv.group(2)}.{arxiv.group(3)}" if arxiv else None,
    }
