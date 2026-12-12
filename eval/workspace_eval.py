"""Evaluates citations, suggested links and research approaches of the running app.

    python -m eval.workspace_eval chat         # these three create and use an account of their own
    python -m eval.workspace_eval links --label llama3.2        # the label names the app's RESEARCH_MODEL
    python -m eval.workspace_eval approaches --label llama3.2
    (judge eval/results/workspace/to_judge.json into judgments.json)
    python -m eval.workspace_eval report

What is compared for the approaches: the same topics, given once as notes with their links ("graph") and
once as the bare titles of those notes ("papers"), so that only the search in the papers is left to
guide them. to_judge.json doesn't say which is which.
"""
import argparse
import json
import random
import re
import time
import unicodedata
import uuid
from collections import defaultdict
from pathlib import Path

import httpx
import pymupdf

HERE = Path(__file__).resolve().parent
PAPERS, OUT = HERE / "papers", HERE / "results" / "workspace"
ACCOUNT = HERE / ".cache" / "workspace_account.json"
SEED = 7
QUESTIONS = {"factual": 5, "conceptual": 3, "comparison": 2, "unanswerable": 2}


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


# ------------------------------------------------------------------ collect
def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", re.sub(r"-\n", "", text)))


def _passage(citation) -> dict:
    """The cited excerpt with the text around it on the page, which is what a reader sees."""
    page = _norm(pymupdf.open(PAPERS / citation["paper"]["filename"])[citation["page"] - 1].get_text())
    excerpt = _norm(citation["excerpt"]).strip("… ")
    at = page.find(excerpt[:40])
    around = page[max(0, at - 300): at + len(excerpt) + 500] if at >= 0 else None
    return {"paper": citation["paper"]["filename"], "page": citation["page"], "excerpt": excerpt, "around": around}


def _claims(answer: str):
    """(sentence, markers) for every sentence that has a citation."""
    marker = r"\[\d+(?:\s*,\s*\d+)*\]"
    answer = re.sub(rf"([.!?])\s*((?:{marker}\s*)+)", r" \2\1 ", answer)
    for sentence in re.split(r"(?<=[.!?:])\s+(?=[A-Z*\-\d])|\n+", answer):
        markers = {int(n) for m in re.findall(marker, sentence) for n in re.findall(r"\d+", m)}
        if markers:
            yield re.sub(rf"\s*{marker}", "", sentence).strip(" *-"), sorted(markers)


class App:
    """The running app, seen by one account. The account is kept, so that papers are indexed only once."""

    def __init__(self, url: str):
        self.http = httpx.Client(base_url=f"{url}/api/", timeout=180)
        account = _read(ACCOUNT) if ACCOUNT.exists() else None
        if not account or self.http.post("auth/login", json=account).status_code != 200:
            account = {"email": f"eval-{uuid.uuid4().hex[:8]}@example.com", "password": uuid.uuid4().hex}
            self.http.post("auth/signup", json=account).raise_for_status()
            _write(ACCOUNT, account)

    def call(self, method: str, path: str, **kwargs):
        response = self.http.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json() if response.content else None

    def wait(self, fetch, done):
        while not done(value := fetch()):
            time.sleep(2)
        return value

    def add_papers(self):
        for path in sorted(PAPERS.glob("*.pdf")):  # a paper that is already there is not added again
            self.call("POST", "papers", files={"file": (path.name, path.read_bytes(), "application/pdf")})
        papers = self.wait(lambda: self.call("GET", "papers"), lambda ps: all(p["status"] in ("ready", "failed") for p in ps))
        assert all(p["status"] == "ready" for p in papers), papers

    def fresh_notes(self, notes) -> dict:
        """The given notes, {key: {title, body}}, and no others. Returns their IDs."""
        for note in self.call("GET", "notes"):
            self.call("DELETE", f"notes/{note['id']}")
        return {key: self.call("POST", "notes", json={"title": n["title"], "body": n["body"]})["id"] for key, n in notes.items()}

    def ask(self, question: str):
        chat = self.call("POST", "chats", json={})["id"]
        self.call("POST", f"chats/{chat}/messages", json={"content": question})
        return self.wait(lambda: self.call("GET", f"chats/{chat}")["messages"][-1], lambda m: m["status"] != "pending")

    def explore(self, note_ids):
        started = time.time()
        new = self.call("POST", "explorations", json={"note_ids": note_ids})["id"]
        result = self.wait(lambda: next(e for e in self.call("GET", "explorations") if e["id"] == new),
                           lambda e: e["status"] != "pending")
        return {**result, "seconds": round(time.time() - started)}


def _save(part: str, value, label: str = "") -> None:
    """Replace a part of outputs.json, or one model's share of it, and write what there is to judge."""
    out = _read(OUT / "outputs.json") if (OUT / "outputs.json").exists() else {}
    out[part] = {**out.get(part, {}), label: value} if label else value
    _write(OUT / "outputs.json", out)
    _write(OUT / "to_judge.json", _to_judge(out))


def run_chat(app: App, data, label: str) -> None:
    items, rng, results = _read(HERE / "testset.json")["items"], random.Random(SEED), []
    app.add_papers()
    for kind, count in QUESTIONS.items():
        for item in rng.sample([i for i in items if i["type"] == kind], count):
            reply = app.ask(item["question"])
            passages = {c["marker"]: _passage(c) for c in reply["citations"]}
            results.append({"id": item["id"], "type": kind, "question": item["question"], "status": reply["status"],
                            "reference": item["reference_answer"], "answer": reply["content"], "evidence": reply["evidence"],
                            "claims": [{"claim": c, "passages": [passages[m] for m in ms if m in passages]}
                                       for c, ms in _claims(reply["content"])]})
            print(kind, reply["status"], reply["evidence"], "|", item["question"][:80])
    _save("chat", results)


def run_links(app: App, data, label: str) -> None:
    ids = app.fresh_notes(data["notes"])
    keys = {note_id: key for key, note_id in ids.items()}
    compared, started = 0, time.time()
    while (step := app.call("POST", "links/suggest", json={}))["compared"]:
        compared += step["compared"]
    suggested = [{"source": keys[l["source_id"]], "target": keys[l["target_id"]], "kind": l["kind"], "reason": l["reason"],
                  "similarity": l["similarity"]} for l in app.call("GET", "links")]
    print(f"{label}: {compared} pairs compared, {len(suggested)} links suggested")
    _save("links", {"compared": compared, "seconds": round(time.time() - started), "suggested": suggested}, label)


def run_approaches(app: App, data, label: str) -> None:
    app.add_papers()
    ids, approaches, runs = app.fresh_notes(data["notes"]), [], []
    for pair in data["pairs"]:  # the links a reader would keep, whatever the model suggested
        source = pair.get("source", pair["a"])
        target = pair["b"] if source == pair["a"] else pair["a"]
        app.call("POST", "links", json={"source_id": ids[source], "target_id": ids[target], "kind": pair["kinds"][0], "reason": pair["reason"]})
    for topic in data["topics"]:
        titles = [app.call("POST", "notes", json={"title": data["notes"][n]["title"]})["id"] for n in topic["notes"]]
        for condition, selected in (("graph", [ids[n] for n in topic["notes"]]), ("papers", titles)):
            result = app.explore(selected)
            passages = {c["marker"]: _passage(c) for c in result["citations"]}
            approaches += [{"topic": topic["id"], "condition": condition, **{k: a[k] for k in ("question", "why", "test")},
                            "facts": [{"text": f["text"], "passage": passages.get(f["marker"])} for f in a["facts"]]}
                           for a in result["approaches"]]
            runs.append({"topic": topic["id"], "condition": condition, "status": result["status"], "error": result["error"],
                         "approaches": len(result["approaches"]), "seconds": result["seconds"]})
            print(topic["id"], condition, result["status"], len(result["approaches"]), "approaches,", result["seconds"], "s")
    _save("approaches", {"runs": runs, "suggested": approaches}, label)


def _numbered(out):
    """Every item to judge, with a stable ID. Approaches are shuffled so their condition can't be seen."""
    claims = [(f"c{n}", c, q) for n, (q, c) in enumerate(((q, c) for q in out.get("chat", []) for c in q["claims"]), 1)]
    links = [(f"{label}/l{n}", link) for label, run in out.get("links", {}).items() for n, link in enumerate(run["suggested"], 1)]
    approaches = []
    for label, run in out.get("approaches", {}).items():
        shuffled = list(run["suggested"])
        random.Random(SEED).shuffle(shuffled)
        approaches += [(f"{label}/a{n}", a) for n, a in enumerate(shuffled, 1)]
    return claims, links, approaches


def _to_judge(out) -> dict:
    data = _read(HERE / "workspace_set.json")["held_out"]
    claims, links, approaches = _numbered(out)
    topics = {t["id"]: [data["notes"][n]["title"] for n in t["notes"]] for t in data["topics"]}
    body = lambda key: f"{data['notes'][key]['title']}: {data['notes'][key]['body']}"
    return {
        "claims": {i: {"question": q["question"], **c} for i, c, q in claims},
        "links": {i: {"source": body(l["source"]), "kind": l["kind"], "target": body(l["target"]), "reason": l["reason"]} for i, l in links},
        "approaches": {i: {"topic": topics[a["topic"]], "question": a["question"], "why": a["why"], "test": a["test"],
                           "facts": {f"{i}.{n}": f for n, f in enumerate(a["facts"], 1)}} for i, a in approaches},
    }


# ------------------------------------------------------------------ report
def _share(values) -> str:
    values = list(values)
    return f"{sum(values)} of {len(values)} ({sum(values) / len(values):.0%})" if values else "none"


def report() -> None:
    data, out, verdicts = _read(HERE / "workspace_set.json")["held_out"], _read(OUT / "outputs.json"), _read(OUT / "judgments.json")
    claims, links, approaches = _numbered(out)
    ok = lambda i: verdicts["items"][i]["ok"]
    lines = ["# Workspace evaluation", "", verdicts["about"], "", "## Citations in chat answers", ""]
    unanswerable = [q for q in out["chat"] if q["type"] == "unanswerable"]
    lines += [f"- Cited claims whose passage supports them: **{_share(ok(i) for i, *_ in claims)}**, from {len(out['chat'])} questions",
              f"- Questions without an answer in the papers that got no cited answer: {_share(q['evidence'] != 'cited' for q in unanswerable)}"]

    expected = [frozenset((p["a"], p["b"])) for p in data["pairs"]]
    pairs = len(data["notes"]) * (len(data["notes"]) - 1) // 2
    lines += ["", "## Suggested links", "", "Meaningful means that the type, the direction and the reason are right.", "",
              "| Model | Suggested links that are meaningful | Expected links found | Pairs compared | Seconds |", "|---|---|---|---|---|"]
    for label, run in out["links"].items():
        own = [(i, l) for i, l in links if i.startswith(f"{label}/")]
        found = {frozenset((l["source"], l["target"])) for i, l in own if ok(i)}
        lines.append(f"| {label} | **{_share(ok(i) for i, _ in own)}** | {_share(p in found for p in expected)} | {run['compared']} of {pairs} | {run['seconds']} |")

    lines += ["", "## Research approaches: notes and links, or paper search alone"]
    for label, run in out["approaches"].items():
        by = defaultdict(list)
        for i, a in approaches:
            if i.startswith(f"{label}/"):
                by[a["condition"]].append((i, a))
        facts = lambda c: [(f"{i}.{n}", f) for i, a in by[c] for n, f in enumerate(a["facts"], 1)]
        cited = lambda a: {f["passage"]["paper"] for f in a["facts"] if f["passage"]}
        rows = {"Approaches": lambda c: str(len(by[c])),
                "Facts with a cited passage": lambda c: _share(bool(f["passage"]) for _, f in facts(c)),
                "Cited facts the passage supports": lambda c: _share(ok(i) for i, f in facts(c) if f["passage"]),
                "Papers cited per approach": lambda c: f"{sum(len(cited(a)) for _, a in by[c]) / len(by[c]):.1f}",
                **{name: (lambda c, key=key: _share(verdicts["items"][i][key] for i, _ in by[c])) for key, name in (
                    ("on_topic", "Fits the chosen notes"), ("open", "Question not already answered in these papers"),
                    ("testable", "Test could prove it wrong"))},
                "All three": lambda c: f"**{_share(all(verdicts['items'][i][k] for k in ('on_topic', 'open', 'testable')) for i, _ in by[c])}**",
                "Seconds per request": lambda c: str(round(sum(r["seconds"] for r in run["runs"] if r["condition"] == c) / len(data["topics"])))}
        lines += ["", f"### {label}", "", "| | Notes and links | Papers alone |", "|---|---|---|"]
        lines += [f"| {name} | {value('graph')} | {value('papers')} |" for name, value in rows.items()]
    lines += ["", "## What went wrong", ""] + [f"- `{i}` {v['note']}" for i, v in verdicts["items"].items() if v.get("note")]
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = {"chat": run_chat, "links": run_links, "approaches": run_approaches}
    parser.add_argument("step", choices=(*steps, "report"))
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--label", default="llama3.2", help="names the model that suggests links and approaches")
    args = parser.parse_args()
    if args.step == "report":
        report()
    else:
        steps[args.step](App(args.url), _read(HERE / "workspace_set.json")["held_out"], args.label)
