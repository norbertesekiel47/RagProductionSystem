"""The README's result tables are the result files, written out."""

import json
import re

from app.evals import readme


def test_every_table_matches_the_result_files() -> None:
    text = readme.PATH.read_text()
    assert readme.filled(text, readme.stored()) == text, "run `python -m app.evals report`"
    assert set(re.findall(r"<!-- results: (\w+) -->", text)) == set(readme.BLOCKS)


def test_a_number_changed_by_hand_is_noticed() -> None:
    text = readme.filled(readme.PATH.read_text(), readme.stored())
    result = next(row for row in readme.stored()["summary"]["systems"] if row["id"] == "agent")["right"]["value"]
    changed = text.replace(f"**{result:.0%} (", "**99% (")
    assert changed != text
    assert readme.filled(changed, readme.stored()) == text


def test_every_file_the_readme_links_to_is_there() -> None:
    for document in ("README.md", "architecture.md", "docs/deploy.md", "evals/LABELLING.md", "corpus/LICENSE.md"):
        path = readme.ROOT / document
        for link in re.findall(r"\]\((?!https?://|#)([^)#]+)", path.read_text()):
            assert (path.parent / link).exists(), f"{document} links to {link}"


def test_the_readme_counts_the_corpus_right() -> None:
    pages = json.loads((readme.ROOT / "corpus" / "manifest.json").read_text())
    current = sum(page["current"] for page in pages)
    assert f"runs on {current} real pages" in readme.PATH.read_text()
    assert f"{len(pages) - current} of them with an older version" in readme.PATH.read_text()


def test_a_half_is_rounded_as_on_the_evaluation_page() -> None:
    assert [readme.percent(share) for share in (0.885, 0.8849, 0.875, 0.0, 1.0)] == ["89%", "88%", "88%", "0%", "100%"]
