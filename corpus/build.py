"""Rebuild the handbook snapshot from pinned GitLab commits.

    python corpus/build.py            fetch every page in sources.tsv and rewrite pages/ and manifest.json
    python corpus/build.py --check    verify that pages/ matches the hashes in manifest.json, offline

Only the standard library is used, so this runs before anything is installed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

HERE = Path(__file__).parent
PROJECT = "42817607"
RAW = "https://gitlab.com/gitlab-com/content-sites/handbook/-/raw/{sha}/content/handbook/{path}"
API = "https://gitlab.com/api/v4/projects/{project}/repository/commits"


@dataclass(frozen=True)
class Page:
    """One page at one commit. `file` is relative to corpus/pages."""

    file: str
    source: str
    title: str
    group: str
    effective: str
    commit: str
    current: bool
    url: str
    sha256: str
    chars: int


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - fixed https host
        return bytes(response.read())


def clean(raw: str) -> tuple[str, str]:
    """Return (title, plain Markdown): headings, lists and tables stay, everything Hugo-specific goes."""
    title = ""
    text = raw.replace("\r\n", "\n").lstrip("\ufeff")
    front = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    if front:
        found = re.search(r"^title:\s*(.+)$", front.group(1), re.M)
        title = found.group(1).strip().strip("\"'") if found else ""
        text = text[front.end() :]
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"\{\{[%<].*?[%>]\}\}", "", text, flags=re.S)
    text = re.sub(r"<(script|style)\b.*?</\1>", "", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"</?[a-zA-Z][^>\n]*>", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\((?:[^()]|\([^()]*\))*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", text)
    text = re.sub(r"(?m)^(#{1,6} .*?)\s*\{#[^}]*\}\s*$", r"\1", text)
    text = re.sub(r"(?m)^\s*\{:.*\}\s*$", "", text)
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])", r"\1", text)
    text = re.sub(r"(?<!\w)_(?=[^\s_])([^_\n]+?)(?<=[^\s_])_(?!\w)", r"\1", text)
    text = html.unescape(text).replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    return title, text


def commit_date(sha: str, path: str) -> str:
    """The date of the last change to this page as of the pinned commit."""
    query = urllib.parse.urlencode({"path": f"content/handbook/{path}", "ref_name": sha, "per_page": 1})
    commits = json.loads(fetch(f"{API.format(project=PROJECT)}?{query}"))
    return str(commits[0]["committed_date"])[:10]


def build_page(row: dict[str, str], current: bool) -> tuple[Page, str]:
    path, sha = row["path"], row["commit"]
    title, text = clean(fetch(RAW.format(sha=sha, path=path)).decode("utf-8"))
    effective = commit_date(sha, path)
    source = re.sub(r"(/_index|/index)?\.md$", "", path)
    name = f"{source.replace('/', '--')}@{effective}.md"
    page = Page(
        file=name,
        source=source,
        title=title or source.rsplit("/", 1)[-1].replace("-", " ").title(),
        group=row["group"],
        effective=effective,
        commit=sha,
        current=current,
        url=f"https://gitlab.com/gitlab-com/content-sites/handbook/-/blob/{sha}/content/handbook/{path}",
        sha256=hashlib.sha256(text.encode()).hexdigest(),
        chars=len(text),
    )
    return page, text


def build() -> int:
    rows = list(csv.DictReader((HERE / "sources.tsv").open(), delimiter="\t"))
    last = {row["path"]: index for index, row in enumerate(rows)}
    with ThreadPoolExecutor(8) as pool:
        jobs = [pool.submit(build_page, row, last[row["path"]] == index) for index, row in enumerate(rows)]
        built = [job.result() for job in jobs]
    out = HERE / "pages"
    out.mkdir(exist_ok=True)
    for stale in out.glob("*.md"):
        stale.unlink()
    for page, text in built:
        (out / page.file).write_text(text)
    manifest = [asdict(page) for page, _ in built]
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"{len(built)} pages, {sum(p.chars for p, _ in built):,} characters")
    return 0


def check() -> int:
    manifest = json.loads((HERE / "manifest.json").read_text())
    bad = []
    for entry in manifest:
        path = HERE / "pages" / entry["file"]
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            bad.append(entry["file"])
    print(f"{len(manifest) - len(bad)} of {len(manifest)} pages match their hash")
    for name in bad:
        print("  changed or missing:", name)
    return 1 if bad else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify hashes offline")
    sys.exit(check() if parser.parse_args().check else build())
