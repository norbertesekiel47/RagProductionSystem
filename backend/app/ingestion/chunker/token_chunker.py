from __future__ import annotations

import re
from dataclasses import dataclass

import tiktoken


@dataclass
class TextChunk:
    text: str
    token_count: int
    chunk_type: str
    chunk_index: int
    section_heading: str | None = None
    page_number: int | None = None


def chunk_text(
    text: str,
    *,
    target: int = 384,
    overlap: int = 50,
    max_tokens: int = 600,
    chunk_type: str = "paragraph",
) -> list[TextChunk]:
    """Token-based chunker with sentence-aware boundaries.

    - target: ideal chunk size in tokens
    - overlap: approximate overlap between adjacent chunks in tokens
    - max_tokens: hard cap for paragraph chunks
    """
    encoding = tiktoken.get_encoding("cl100k_base")

    # Split into sentences using regex
    raw_sentences = re.split(r"(?<=[.!?])\s+", text)
    raw_sentences = [s.strip() for s in raw_sentences if s.strip()]
    if not raw_sentences:
        return []

    # Pre-compute token counts once to avoid repeated encoding
    sentence_data: list[tuple[str, int]] = [
        (s, len(encoding.encode(s))) for s in raw_sentences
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
                chunk_index=len(chunks),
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
                        chunk_index=len(chunks),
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
                chunk_index=len(chunks),
            )
        )

    # Renumber indices
    for idx, c in enumerate(chunks):
        c.chunk_index = idx

    return chunks
