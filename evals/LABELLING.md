# How the questions were written

Each line of `questions.jsonl` is one question:

```json
{"id": "a-001", "category": "lookup", "persona": "new_hire",
 "question": "…", "expected": "answer", "answer": "one or two sentences",
 "key_facts": [["10 days", "ten days"], ["manager approval"]],
 "needs": [{"fact": "…", "any_of": [{"file": "finance--expenses@2026-12-10.md", "quote": "word for word"}]}],
 "note": "why this is hard, or what the trap is"}
```

- `needs` lists each separate fact the answer rests on. `any_of` lists every page and sentence that states it, so a system that finds an equally good source is not marked wrong.
- `key_facts` lists what a correct answer must contain. Each entry is a list of spellings, and any one of them counts.
- `quote` is copied from `corpus/pages/<file>` word for word, one line or one table row, 15 to 420 characters.

| Category | What it tests |
|---|---|
| `lookup` | one fact in one page, asked in different words from the page |
| `table` | a value that sits in a table row |
| `multi_hop` | two or more facts from different pages or far-apart sections |
| `version` | a rule that changed: the current value, the old value, or the difference |
| `calculation` | arithmetic on numbers from the page |
| `false_premise` | the question assumes something the page contradicts, so a good answer corrects it |
| `unanswerable` | nothing in the snapshot answers it, though it sounds as if something should |
| `restricted` | a page answers it, but not one this person may open. The right answer is the same refusal as `unanswerable`, with no hint that a page exists |

The labels were drafted by a language model (Claude) reading the pages, then checked by `evals/validate.py` and by a second pass described in the README. They are not human labels.
