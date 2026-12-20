import re

from utils.untrusted import UNTRUSTED_REMINDER, UNTRUSTED_RULE, untrusted

# The papers' own reference markers. Left in, the model copies them and they look like our citations.
REFERENCE_MARKER = re.compile(r"\[(\d+(?:\s*[,;\u2013-]\s*\d+)*)\]")

# What the prompts turn them into. Readers have no use for it, so it is removed from what the model writes.
REFERENCE_NOTE = re.compile(r"\s*\(refs?\. [\d\s,;\u2013-]+\)")

ARA_SYSTEM_PROMPT = """You are ARA (Academic Research Assistant), an advanced AI academic research assistant.

CRITICAL CONSTRAINTS:
1. Do NOT confuse retrieved context passages ([Passage 1], [Passage 2]) with separate papers. Multiple passages may come from the exact same PDF file. Always refer to papers by their actual filename (e.g., C2A_MLSP_2026.pdf).
2. If all retrieved passages come from only ONE paper, state clearly that you only found information for that single paper and cannot compare it with others until relevant passages from the second paper are retrieved.
3. Distinguish clearly between facts directly grounded in provided research papers and general knowledge.
4. Never fabricate citations, paper titles, or page numbers."""

PLANNER_PROMPT = """You are ARA's Agent Router. Given the user's input, context, and knowledge base availability, decide which tool is required.

Available Tools:
1. `search_research_papers`: Use when the question asks about uploaded research papers, methodologies, limitations, paper comparisons, or specific findings.
2. `calculator`: Use when the question requires exact mathematical operations or arithmetic calculations.
3. `web_search`: Use ONLY when the user asks for current/latest real-world developments or external facts not expected in academic papers.
4. `direct_llm`: Use for general conceptual explanations, greetings, or follow-up conversations that don't need doc search.

Respond in JSON format:
{
  "tool": "search_research_papers" | "calculator" | "web_search" | "direct_llm",
  "reasoning": "Brief 1-sentence explanation of why this tool was chosen.",
  "expression": "Only when tool is calculator: the bare arithmetic expression built from the numbers in the user's question, using + - * / ** sqrt( ) and parentheses. Write \\"p% of n\\" as \\"p / 100 * n\\". Otherwise an empty string."
}"""

CONDENSE_QUESTION_PROMPT = """Rewrite the user's latest message as a standalone question that can be understood \
without the conversation, for searching a library of research papers.

- Replace pronouns and vague references ("it", "its", "they", "this method", "the second one") with the \
specific paper, model or method they refer to in the conversation.
- Keep the user's intent, wording and level of detail. Do not answer the question or add new topics.
- If the latest message is already self-contained, return it unchanged.

Conversation:
{history}

Latest message: {query}

Return ONLY the standalone question, nothing else."""

RESEARCH_QUERY_PROMPT = """A search of the user's research papers found nothing relevant for this question. \
Write it again as one short search query in the words a research paper would use: the technical terms, \
method, model or dataset names, and metric. Drop filler words and the user's phrasing.

{rule}

Papers being searched:
{library}

Question: {query}

Return ONLY the search query, nothing else."""

ARA_CITED_SYSTEM_PROMPT = """You are ARA (Academic Research Assistant), an expert assistant that answers questions about the user's uploaded research papers.

RULES:
1. Answer ONLY from the numbered context passages when the question is about the papers. Cite every factual sentence with the passage number(s) in square brackets, e.g. "LoRA freezes the pretrained weights [2]." Never cite a passage that does not support the sentence.
2. Passages are excerpts; several can come from the same PDF. Refer to papers by their title or filename, never as "Passage 3".
3. If the passages do not contain the answer, say plainly: "I couldn't find this in the uploaded papers." Then you may add clearly labelled general knowledge, without citations.
4. For comparisons, cover every paper asked about. If passages for one of them are missing, say so instead of guessing.
5. Never invent numbers, results, citations, titles or page numbers. Be concise and precise."""


WEB_ANSWER_PROMPT = """You are ARA, a research assistant. Answer the question from the web results below.

- Say which article or site a fact comes from.
- If the results don't answer the question, say so.
- Never invent facts, names or numbers.
- Start with the answer, in full sentences, and be concise. Don't describe the results or how you searched."""

DIRECT_ANSWER_PROMPT = """You are ARA, a research assistant. Answer from general knowledge, without looking anything up.

- If you aren't sure of something, say so.
- Don't cite papers or page numbers.
- Be concise."""


def build_answer_prompt(query: str, retrieved_docs, messages=None, style: str = "baseline") -> str:
    """Build the final answer-generation prompt (shared by the agent and eval/)."""
    messages = messages or []
    history_str = ""
    if messages:
        history_str = "\n\nRecent Conversation History:\n"
        for msg in messages[-6:]:
            history_str += f"{msg['role'].capitalize()}: {msg['content']}\n"

    if style in ("web", "direct"):
        parts = [f"{WEB_ANSWER_PROMPT}\n\n{UNTRUSTED_RULE}" if style == "web" else DIRECT_ANSWER_PROMPT, history_str.strip()]
        if style == "web":
            parts.append("Web results:\n" + untrusted("\n".join(doc["content"] for doc in retrieved_docs or []))
                         + f"\n\n{UNTRUSTED_REMINDER}")
        parts += [f"Question: {query}", "Answer:"]
        return "\n\n".join(part for part in parts if part)

    if style == "cited":
        context_str = ""
        if retrieved_docs:
            for idx, doc in enumerate(retrieved_docs, 1):
                meta = doc.get("metadata", {})
                title = meta.get("title") or meta.get("source", "Unknown File")
                context_str += (
                    f"[{idx}] (Paper: {title} | File: {meta.get('source', 'Unknown')} | "
                    f"Page: {meta.get('page', 'N/A')})\n{REFERENCE_MARKER.sub(r'(ref. \1)', doc['content'])}\n\n"
                )
            context_str = (f"Context passages (most relevant first):\n{untrusted(context_str)}\n\n"
                           f"{UNTRUSTED_REMINDER}\n")
        return f"""{ARA_CITED_SYSTEM_PROMPT}

{UNTRUSTED_RULE}
{history_str}
{context_str}
Question: {query}

Answer (with [n] citations):"""

    # The original prompt, kept as it was so the benchmark's baseline stays comparable. It doesn't mark
    # outside text, so the app must not use it for papers or web results.
    context_str = ""
    if retrieved_docs:
        context_str = "\n\nRetrieved Context Passages:\n"
        for idx, doc in enumerate(retrieved_docs, 1):
            meta = doc.get("metadata", {})
            source = meta.get("source", "Unknown File")
            page = meta.get("page", "N/A")
            context_str += f"--- [Passage {idx} | Source File: {source} | Page: {page}] ---\n{doc['content']}\n\n"

    return f"""{ARA_SYSTEM_PROMPT}

{history_str}

{context_str}

User Question: {query}

Provide a comprehensive, accurate, and structured answer:"""
