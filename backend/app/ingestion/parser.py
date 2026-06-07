from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ParsedDocument:
    text: str
    source_type: str = "unknown"
    metadata: dict[str, Any] = field(default_factory=dict)
    elements: list[dict[str, Any]] = field(default_factory=list)


class ParseError(Exception):
    """Raised when a document cannot be parsed."""


EXTENSION_MAP: dict[str, str] = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "docx",
    ".txt": "text",
    ".html": "html",
    ".htm": "html",
}


def _detect_type(file_path: str) -> str:
    ext = Path(file_path).suffix.lower()
    return EXTENSION_MAP.get(ext, "unknown")


def _parse_with_unstructured(file_path: str) -> tuple[str | None, list[dict[str, Any]]]:
    try:
        from unstructured.partition.auto import partition

        elements = partition(filename=file_path)
        parts: list[str] = []
        structured: list[dict[str, Any]] = []
        for el in elements:
            if not hasattr(el, "text") or not el.text:
                continue
            parts.append(el.text)
            el_type = type(el).__name__
            level: int | None = None
            if el_type == "Title" and hasattr(el, "metadata"):
                depth = getattr(el.metadata, "category_depth", None)
                if depth is None and hasattr(el.metadata, "to_dict"):
                    meta_dict = el.metadata.to_dict()
                    depth = meta_dict.get("category_depth")
                if depth is not None:
                    level = int(depth) + 1
            structured.append({"type": el_type, "text": el.text, "level": level})
        if not parts:
            return None, []
        return "\n\n".join(parts), structured
    except Exception as exc:
        logger.warning("unstructured parse failed: %s", exc)
        return None, []


def _parse_with_markitdown(file_path: str) -> str | None:
    try:
        from markitdown import MarkItDown

        md = MarkItDown()
        result = md.convert(file_path)
        text = result.text_content if result else ""
        return text if text.strip() else None
    except Exception as exc:
        logger.warning("markitdown parse failed: %s", exc)
        return None


def _parse_with_pypdf(file_path: str) -> str | None:
    try:
        from pypdf import PdfReader

        reader = PdfReader(file_path)
        parts: list[str] = []
        for page in reader.pages:
            txt = page.extract_text()
            if txt:
                parts.append(txt)
        text = "\n\n".join(parts)
        return text if text.strip() else None
    except Exception as exc:
        logger.warning("pypdf parse failed: %s", exc)
        return None


def _parse_with_python_docx(file_path: str) -> str | None:
    try:
        from docx import Document

        doc = Document(file_path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        text = "\n\n".join(parts)
        return text if text.strip() else None
    except Exception as exc:
        logger.warning("python-docx parse failed: %s", exc)
        return None


def _extract_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Extract simple key: value frontmatter from the first lines of markdown text.

    Returns (metadata_dict, remaining_text).
    """
    lines = text.splitlines()
    metadata: dict[str, Any] = {}
    i = 0
    for line in lines:
        stripped = line.strip()
        if stripped == "":
            i += 1
            continue
        if ":" in stripped and not stripped.startswith("#"):
            key, _, value = stripped.partition(":")
            key = key.strip()
            value = value.strip()
            if key and value:
                metadata[key.lower().replace(" ", "_")] = value
            i += 1
        else:
            break
    remaining = "\n".join(lines[i:]).strip()
    return metadata, remaining


def _extract_frontmatter_from_raw(raw_text: str) -> tuple[dict[str, Any], str]:
    """Extract simple key: value frontmatter from raw text before structural parsing.

    Returns (metadata_dict, remaining_text). Handles merged lines by splitting
    on known keys. Skips the first title/heading if present.
    """
    lines = raw_text.splitlines()
    metadata: dict[str, Any] = {}
    i = 0

    # Skip initial blank lines and the first heading if present
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped == "" or stripped.startswith("#"):
            i += 1
        else:
            break

    # Now collect key:value lines
    known_keys = {"department", "access_level", "author", "date", "version", "title"}
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped == "":
            i += 1
            continue
        if ":" in stripped and not stripped.startswith("#"):
            parts = _split_key_value_line(stripped, known_keys)
            if parts:
                for key, value in parts:
                    metadata[key.lower().replace(" ", "_")] = value.strip()
                i += 1
            else:
                break
        else:
            break

    remaining = "\n".join(lines[i:]).strip()
    return metadata, remaining


def _split_key_value_line(line: str, known_keys: set[str]) -> list[tuple[str, str]] | None:
    """Split a line that may contain multiple key:value pairs.

    Returns list of (key, value) tuples, or None if no valid pairs found.
    """
    # Try simple split on ": " first (handles the common single-pair case)
    if ": " in line:
        key, value = line.split(": ", 1)
        key = key.strip()
        value = value.strip()
        if key and value:
            return [(key, value)]

    # Fallback: word-by-word parsing for merged lines
    results: list[tuple[str, str]] = []
    words = line.split()
    current_key_words: list[str] = []
    current_value_parts: list[str] = []
    state: str = "key"  # "key" or "value"

    for word in words:
        if ":" in word:
            # Colon found in word - this marks end of key
            key_part, _, value_part = word.partition(":")
            if state == "key":
                current_key_words.append(key_part)
                key = " ".join(current_key_words)
                if value_part:
                    current_value_parts.append(value_part)
                state = "value"
            else:
                # A second colon while in value state - save previous pair
                if current_key_words:
                    results.append((" ".join(current_key_words), " ".join(current_value_parts)))
                current_key_words = [key_part]
                current_value_parts = [value_part] if value_part else []
                state = "value"
        elif state == "key":
            current_key_words.append(word)
        else:
            current_value_parts.append(word)

    if current_key_words:
        results.append((" ".join(current_key_words), " ".join(current_value_parts)))

    if not results:
        return None

    # Validate: at least one key should look like metadata
    for key, _ in results:
        normalized = key.lower().replace(" ", "_")
        if normalized in known_keys or len(key) > 2:
            return results
    return None


def parse_file(file_path: str) -> ParsedDocument:
    if not os.path.exists(file_path):
        raise ParseError(f"File not found: {file_path}")

    if os.path.getsize(file_path) == 0:
        raise ParseError("File is empty")

    source_type = _detect_type(file_path)
    text: str | None = None
    elements: list[dict[str, Any]] = []

    # Extract frontmatter from raw file for markdown before structural parsing
    metadata: dict[str, Any] = {}
    if source_type == "markdown":
        try:
            with open(file_path, encoding="utf-8") as f:
                raw_text = f.read()
            metadata, _ = _extract_frontmatter_from_raw(raw_text)
        except Exception:
            pass

    # Primary: unstructured
    text, elements = _parse_with_unstructured(file_path)

    # Fallbacks by file type
    if text is None:
        if source_type == "markdown":
            text = _parse_with_markitdown(file_path)
        elif source_type == "pdf":
            text = _parse_with_pypdf(file_path)
        elif source_type == "docx":
            text = _parse_with_python_docx(file_path)

    if text is None or not text.strip():
        raise ParseError("No extractable text found in file")

    # For markdown, also try to extract frontmatter from parsed text as fallback
    if source_type == "markdown" and not metadata:
        metadata, text = _extract_frontmatter_from_raw(text)
    elif source_type == "markdown":
        # We already have metadata from raw text; strip frontmatter from parsed text
        _, text = _extract_frontmatter_from_raw(text)

    return ParsedDocument(text=text, source_type=source_type, elements=elements, metadata=metadata)
