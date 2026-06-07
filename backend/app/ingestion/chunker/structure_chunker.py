from __future__ import annotations

import re
from dataclasses import dataclass

import tiktoken

from app.ingestion.chunker.token_chunker import TextChunk
from app.ingestion.structure import DocumentTree


@dataclass
class StructureChunk(TextChunk):
    section_heading: str | None = None


def _get_current_heading(heading_stack: list[tuple[int, str]]) -> str | None:
    if not heading_stack:
        return None
    return heading_stack[-1][1]


def _is_frontmatter_only(text: str) -> bool:
    """Return True if every non-blank line looks like a key:value frontmatter line.

    Frontmatter lines contain a colon, have a reasonably short key, and the value
    does not end with sentence-terminating punctuation (which would indicate prose).
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False
    for line in lines:
        if line.startswith(("#", "|", "-", "*", "+", "`")):
            return False
        if ":" not in line:
            return False
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if not key or not value:
            return False
        if len(key) > 40:
            return False
        if value[-1] in ".!?":
            return False
    return True


def _split_into_sentences(text: str) -> list[str]:
    """Split text into sentences, preserving sentence-ending punctuation."""
    raw = re.split(r"(?<=[.!?])\s+", text)
    sentences = [s.strip() for s in raw if s.strip()]
    return sentences


def _chunk_text_with_boundaries(
    text: str,
    *,
    target: int = 384,
    overlap: int = 50,
    max_tokens: int = 600,
    chunk_type: str = "paragraph",
    section_heading: str | None = None,
    chunk_index_start: int = 0,
    page_number: int | None = None,
) -> list[TextChunk]:
    """Split text into chunks respecting sentence boundaries.

    - target: ideal chunk size in tokens
    - overlap: approximate overlap between adjacent chunks in tokens
    - max_tokens: hard cap for paragraph chunks
    """
    encoding = tiktoken.get_encoding("cl100k_base")
    sentences = _split_into_sentences(text)
    if not sentences:
        return []

    sentence_data: list[tuple[str, int]] = [
        (s, len(encoding.encode(s))) for s in sentences
    ]

    chunks: list[TextChunk] = []
    current_chunk: list[tuple[str, int]] = []
    current_tokens = 0

    def _flush() -> None:
        nonlocal current_chunk, current_tokens
        if not current_chunk:
            return
        chunk_str = " ".join(s for s, _ in current_chunk)
        chunks.append(
            TextChunk(
                text=chunk_str,
                token_count=current_tokens,
                chunk_type=chunk_type,
                chunk_index=0,  # placeholder
                section_heading=section_heading,
                page_number=page_number,
            )
        )
        # Compute overlap for next chunk
        overlap_chunk: list[tuple[str, int]] = []
        overlap_tokens = 0
        for s, t in reversed(current_chunk):
            if overlap_tokens + t > overlap:
                break
            overlap_chunk.insert(0, (s, t))
            overlap_tokens += t
        current_chunk = overlap_chunk
        current_tokens = overlap_tokens

    i = 0
    while i < len(sentence_data):
        sentence, s_tokens = sentence_data[i]

        # Sentence exceeds max_tokens -> hard-cut in token space
        if s_tokens > max_tokens:
            _flush()
            sentence_tokens = encoding.encode(sentence)
            idx = 0
            while idx < len(sentence_tokens):
                end = min(idx + target, len(sentence_tokens))
                chunk_toks = sentence_tokens[idx:end]
                chunk_str = encoding.decode(chunk_toks)
                chunks.append(
                    TextChunk(
                        text=chunk_str,
                        token_count=len(chunk_toks),
                        chunk_type=chunk_type,
                        chunk_index=0,
                        section_heading=section_heading,
                        page_number=page_number,
                    )
                )
                next_idx = end - overlap
                if next_idx <= idx:
                    next_idx = end
                idx = next_idx
            i += 1
            continue

        # Adding sentence would exceed hard cap
        if current_tokens + s_tokens > max_tokens:
            _flush()

        # Current chunk is large enough and next sentence pushes over target+100
        if current_tokens + s_tokens > target + 100 and current_tokens >= target - 100:
            _flush()

        current_chunk.append((sentence, s_tokens))
        current_tokens += s_tokens
        i += 1

    # Final chunk
    if current_chunk:
        chunk_str = " ".join(s for s, _ in current_chunk)
        chunks.append(
            TextChunk(
                text=chunk_str,
                token_count=current_tokens,
                chunk_type=chunk_type,
                chunk_index=0,
                section_heading=section_heading,
                page_number=page_number,
            )
        )

    # Assign contiguous indices
    for idx, c in enumerate(chunks):
        c.chunk_index = chunk_index_start + idx

    return chunks


def chunk_tree(
    tree: DocumentTree,
    *,
    target: int = 384,
    overlap: int = 50,
    max_tokens: int = 600,
    fallback_heading: str = "<no heading>",
) -> list[TextChunk]:
    """Create structure-aware chunks from a DocumentTree.

    - Tables are emitted atomically (chunk_type='table', never split).
    - Every chunk inherits the nearest parent section_heading.
    - Paragraphs are split at sentence boundaries when possible.
    - If no headings exist, fallback_heading is used for all chunks.
    """
    encoding = tiktoken.get_encoding("cl100k_base")
    chunks: list[TextChunk] = []
    heading_stack: list[tuple[int, str]] = []

    for node in tree.nodes:
        if node.node_type == "heading":
            level = node.heading_level or 1
            text = node.text
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, text))
            continue

        section_heading = _get_current_heading(heading_stack) or fallback_heading

        if node.node_type == "table":
            token_count = len(encoding.encode(node.text))
            chunks.append(
                TextChunk(
                    text=node.text,
                    token_count=token_count,
                    chunk_type="table",
                    chunk_index=len(chunks),
                    section_heading=section_heading,
                    page_number=node.page_number,
                )
            )
        elif node.node_type in ("paragraph", "list", "code"):
            if node.node_type in ("paragraph", "list") and _is_frontmatter_only(node.text):
                token_count = len(encoding.encode(node.text))
                chunks.append(
                    TextChunk(
                        text=node.text,
                        token_count=token_count,
                        chunk_type="frontmatter",
                        chunk_index=len(chunks),
                        section_heading=section_heading,
                        page_number=node.page_number,
                    )
                )
            else:
                node_chunks = _chunk_text_with_boundaries(
                    node.text,
                    target=target,
                    overlap=overlap,
                    max_tokens=max_tokens,
                    chunk_type=node.node_type,
                    section_heading=section_heading,
                    chunk_index_start=len(chunks),
                    page_number=node.page_number,
                )
                chunks.extend(node_chunks)

    return chunks
