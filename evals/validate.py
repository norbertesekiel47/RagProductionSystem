"""Check every evaluation question against the handbook snapshot.

    python evals/validate.py [file.jsonl ...]     defaults to evals/questions.jsonl

A question is rejected when its quote is not in the page word for word, when the asker could not
read the page that answers it, or when a refusal question carries an answer. Standard library only.
"""

from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
CORPUS = HERE.parent / "corpus"

PERSONAS: dict[str, set[str]] = {
    "new_hire": {"everyone"},
    "support_engineer": {"everyone", "support"},
    "infra_engineer": {"everyone", "engineering"},
    "security_engineer": {"everyone", "engineering", "security"},
    "people_partner": {"everyone", "people"},
    "finance_analyst": {"everyone", "finance"},
}
CATEGORIES = {
    "lookup",
    "table",
    "multi_hop",
    "version",
    "calculation",
    "false_premise",
    "unanswerable",
    "restricted",
}
REFUSALS = {"unanswerable", "restricted"}


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def problems(q: dict, pages: dict[str, dict], texts: dict[str, str]) -> list[str]:
    out: list[str] = []
    for key in ("id", "category", "persona", "question", "answer", "expected", "needs"):
        if key not in q:
            out.append(f"missing {key}")
    if out:
        return out
    if q["category"] not in CATEGORIES:
        out.append(f"unknown category {q['category']}")
    if q["persona"] not in PERSONAS:
        return [*out, f"unknown persona {q['persona']}"]
    groups = PERSONAS[q["persona"]]
    refuse = q["category"] in REFUSALS
    if q["expected"] != ("refuse" if refuse else "answer"):
        out.append(f"expected should be {'refuse' if refuse else 'answer'}")
    if not refuse and not q.get("key_facts"):
        out.append("an answerable question needs key_facts")
    if not refuse and not q["needs"]:
        out.append("an answerable question needs evidence")
    if q["category"] == "multi_hop" and len(q["needs"]) < 2:
        out.append("multi_hop needs two pieces of evidence")
    if q["category"] == "unanswerable" and q["needs"]:
        out.append("unanswerable must have no evidence")
    for need in q["needs"]:
        if not need.get("any_of"):
            out.append("a need has no source")
        for source in need.get("any_of", []):
            page = pages.get(source["file"])
            if page is None:
                out.append(f"no such page {source['file']}")
                continue
            quote = norm(source["quote"])
            if len(quote) < 15 or len(quote) > 420:
                out.append(f"quote length {len(quote)}: {source['quote'][:50]}")
            if quote not in texts[source["file"]]:
                out.append(f"quote not in {source['file']}: {source['quote'][:80]}")
            readable = page["group"] in groups
            if q["category"] == "restricted" and readable:
                out.append(f"restricted, but {q['persona']} can read {source['file']}")
            if not refuse and not readable:
                out.append(f"{q['persona']} cannot read {source['file']}")
    return out


def main(paths: list[str]) -> int:
    manifest = json.loads((CORPUS / "manifest.json").read_text())
    pages = {p["file"]: p for p in manifest}
    texts = {name: norm((CORPUS / "pages" / name).read_text()) for name in pages}
    files = [Path(p) for p in paths] or [HERE / "questions.jsonl"]
    questions = [json.loads(line) for f in files for line in f.read_text().splitlines() if line.strip()]
    bad = 0
    seen: collections.Counter[str] = collections.Counter(q.get("id", "?") for q in questions)
    for q in questions:
        found = problems(q, pages, texts)
        if seen[q.get("id", "?")] > 1:
            found.append("duplicate id")
        for problem in found:
            print(f"{q.get('id', '?')}: {problem}")
        bad += bool(found)
    by_category = collections.Counter(q.get("category", "?") for q in questions)
    print(f"{len(questions) - bad} of {len(questions)} questions pass  {dict(sorted(by_category.items()))}")
    return 1 if bad or not questions else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
