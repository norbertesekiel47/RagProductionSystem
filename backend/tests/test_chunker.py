"""Splitting pages into passages: exact slices, nothing lost, never too big."""

from __future__ import annotations

import time
from functools import cache
from itertools import pairwise

import pytest

from app.core.seed import bundled_documents
from app.ingest.chunk import LIMIT, Passage, split_page
from app.ingest.store import NewDocument


@cache
def handbook() -> list[tuple[NewDocument, list[Passage]]]:
    return [(document, split_page(document.title, document.body)) for document in bundled_documents()]


def header_of(text: str, passage: Passage) -> str:
    """What a table passage repeats above its own rows."""
    rows = text[passage.start : passage.end]
    assert passage.body.endswith(rows)
    return passage.body.removesuffix(rows)


def lost_lines(text: str, passages: list[Passage]) -> list[str]:
    """Lines with text that no passage covers. Works on positions, without the splitter's own rules."""
    covered = bytearray(len(text))
    for passage in passages:
        spans = [(passage.start, passage.end)]
        if header := header_of(text, passage):
            at = text.rfind(header, 0, passage.start)
            spans.append((at, at + len(header)))
        for start, end in spans:
            covered[start:end] = b"\1" * (end - start)
    lost, offset = [], 0
    for line in text.splitlines(keepends=True):
        if any(not covered[offset + n] and not char.isspace() for n, char in enumerate(line)):
            lost.append(line.strip())
        offset += len(line)
    return lost


# ---------------------------------------------------------------- every page of the real corpus


def test_every_passage_of_the_handbook_is_an_exact_slice_of_its_page() -> None:
    for document, passages in handbook():
        for passage in passages:
            header = header_of(document.body, passage)
            assert header == "" or passage.kind == "table", document.id
            assert header in document.body[: passage.start], document.id


def test_no_line_of_the_handbook_is_lost_except_headings_which_become_the_path() -> None:
    for document, passages in handbook():
        lost = lost_lines(document.body, passages)
        assert [line for line in lost if not line.startswith("#")] == [], document.id


def test_every_heading_with_text_under_it_is_in_the_path_of_a_passage() -> None:
    for document, passages in handbook():
        assert all(passage.heading.startswith(document.title) for passage in passages)
        steps = {step for passage in passages for step in passage.heading.split(" > ")}
        lines = [line.strip() for line in document.body.splitlines() if line.strip()]
        lost = set(lost_lines(document.body, passages))
        for line, following in pairwise(lines):
            if line in lost and not following.startswith("#"):
                assert any(step in line for step in steps), f"{document.id}: {line}"


def test_no_passage_of_the_handbook_is_too_big_or_empty() -> None:
    bodies = [passage.body for _, passages in handbook() for passage in passages]
    assert max(len(body) for body in bodies) <= LIMIT
    assert all(body.strip() for body in bodies)


def test_passages_of_the_handbook_are_in_page_order_and_do_not_overlap() -> None:
    for document, passages in handbook():
        assert all(a.end <= b.start for a, b in pairwise(passages)), document.id


# ---------------------------------------------------------------- small cases


def test_the_heading_path_follows_the_levels() -> None:
    text = "intro\n\n# One\n\na\n\n## Two\n\nb\n\n### Three\n\nc\n\n## Four\n\nd\n"
    assert [(p.heading, p.body) for p in split_page("Page", text)] == [
        ("Page", "intro"),
        ("Page > One", "a"),
        ("Page > One > Two", "b"),
        ("Page > One > Two > Three", "c"),
        ("Page > One > Four", "d"),
    ]


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_a_hash_inside_a_code_fence_is_not_a_heading(fence: str) -> None:
    code = f"{fence}bash\n# install it\nmake all\n\n# then run it\n{fence}"
    (passage,) = split_page("Page", f"# Setup\n\n{code}\n")
    assert passage.heading == "Page > Setup"
    assert passage.body == code


def test_a_code_block_is_not_cut_in_two() -> None:
    code = "```\n" + "\n\n".join(f"step {n} does something useful" for n in range(40)) + "\n```"
    text = "# Run\n\n" + "Words before it. " * 40 + f"\n\n{code}\n"
    assert any(code in passage.body for passage in split_page("Page", text))


def test_a_fence_that_never_closes_keeps_the_rest_of_the_page() -> None:
    text = "# Setup\n\n```\nmake all\n# still code\n"
    assert lost_lines(text, split_page("Page", text)) == ["# Setup"]


def test_a_long_paragraph_is_cut_between_sentences() -> None:
    text = " ".join(f"This is sentence number {n} of the policy." for n in range(150))
    passages = split_page("Page", text)
    assert len(passages) > 1
    assert all(p.body.startswith("This is") and p.body.endswith("policy.") for p in passages)


def test_a_long_word_with_no_space_is_still_cut() -> None:
    passages = split_page("Page", "x" * 10_000)
    assert "".join(p.body for p in passages) == "x" * 10_000
    assert max(len(p.body) for p in passages) <= LIMIT


def test_each_part_of_a_long_table_repeats_the_header() -> None:
    header = "| Country | Days |\n|---------|------|\n"
    rows = [f"| Country number {n} | {n} days of leave |" for n in range(120)]
    passages = split_page("Page", header + "\n".join(rows) + "\n")
    assert len(passages) > 1
    assert all(p.kind == "table" and p.body.startswith(header) for p in passages)
    assert [row for p in passages for row in p.body.removeprefix(header).split("\n")] == rows


@pytest.mark.xfail(strict=True, reason="tables with only a blank line between them are joined under the first header")
def test_a_second_table_keeps_its_own_header() -> None:
    first = "| Phase | Meaning |\n|---|---|\n| Open | It is new |\n"
    header = "| Category | Meaning |\n|---|---|\n"
    rows = "".join(f"| Category {n} | A kind of incident that needs a team |\n" for n in range(60))
    passages = split_page("Page", f"{first}\n{header}{rows}")
    last = next(p for p in passages if "Category 59" in p.body)
    assert last.body.startswith(header)


def test_a_page_of_headings_only_gives_no_passages() -> None:
    assert split_page("Page", "# One\n\n## Two\n") == []


def test_a_heading_full_of_spaces_is_split_at_once() -> None:
    started = time.monotonic()
    (passage,) = split_page("Page", "# a" + " " * 1_500 + "b\n\ntext\n")
    assert time.monotonic() - started < 0.5
    assert passage.heading.endswith("b")
