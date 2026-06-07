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


def parse_file(file_path: str) -> ParsedDocument:
    if not os.path.exists(file_path):
        raise ParseError(f"File not found: {file_path}")

    if os.path.getsize(file_path) == 0:
        raise ParseError("File is empty")

    source_type = _detect_type(file_path)
    text: str | None = None
    elements: list[dict[str, Any]] = []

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

    return ParsedDocument(text=text, source_type=source_type, elements=elements)
