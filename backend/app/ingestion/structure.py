from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.ingestion.parser import ParsedDocument


@dataclass
class TreeNode:
    node_type: str  # heading, paragraph, table, list, code
    text: str
    heading_level: int | None = None
    page_number: int | None = None


@dataclass
class DocumentTree:
    nodes: list[TreeNode] = field(default_factory=list)
    title: str | None = None


def _is_heading(line: str) -> tuple[bool, int, str]:
    match = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
    if match:
        level = len(match.group(1))
        text = match.group(2).strip()
        return True, level, text
    return False, 0, ""


def _is_table_row(line: str) -> bool:
    return "|" in line.strip()


def _is_table_separator(line: str) -> bool:
    stripped = line.strip()
    return (
        stripped.startswith("|")
        and stripped.endswith("|")
        and "-" in stripped
        and all(c in "|-: " for c in stripped)
    )


def _is_list_item(line: str) -> bool:
    stripped = line.strip()
    return bool(re.match(r"^(\s*)([-*+]|\d+\.)\s+", stripped))


def _is_code_fence(line: str) -> tuple[bool, str]:
    match = re.match(r"^(```+)(.*)$", line.strip())
    if match:
        return True, match.group(1)
    return False, ""


def _get_page_number(el: dict[str, Any]) -> int | None:
    """Extract page_number from unstructured element metadata if available."""
    metadata = el.get("metadata")
    if metadata is None:
        return None
    if isinstance(metadata, dict):
        return metadata.get("page_number")
    # unstructured metadata objects may have attributes
    page = getattr(metadata, "page_number", None)
    if page is not None:
        try:
            return int(page)
        except (ValueError, TypeError):
            return None
    # Some unstructured versions store metadata as a dict via to_dict()
    if hasattr(metadata, "to_dict"):
        try:
            meta_dict = metadata.to_dict()
            page = meta_dict.get("page_number")
            if page is not None:
                return int(page)
        except Exception:
            pass
    return None


def _analyze_from_elements(elements: list[dict[str, Any]]) -> DocumentTree:
    """Build DocumentTree from unstructured element data."""
    nodes: list[TreeNode] = []
    current_list_lines: list[str] = []
    in_list = False
    last_page_number: int | None = None

    for el in elements:
        el_type = el.get("type", "")
        text = el.get("text", "")
        level = el.get("level")

        if not text.strip():
            continue

        # Track page number from element metadata
        page_num = _get_page_number(el)
        if page_num is not None:
            last_page_number = page_num

        if el_type == "Title":
            if in_list:
                nodes.append(TreeNode(
                    node_type="list",
                    text="\n".join(current_list_lines),
                    page_number=last_page_number,
                ))
                current_list_lines = []
                in_list = False
            h_level = 1 if level is None else int(level)
            nodes.append(TreeNode(
                node_type="heading",
                text=text,
                heading_level=h_level,
                page_number=last_page_number,
            ))

        elif el_type == "ListItem":
            in_list = True
            current_list_lines.append(text)

        elif el_type == "Table":
            if in_list:
                nodes.append(TreeNode(
                    node_type="list",
                    text="\n".join(current_list_lines),
                    page_number=last_page_number,
                ))
                current_list_lines = []
                in_list = False
            nodes.append(TreeNode(
                node_type="table",
                text=text,
                page_number=last_page_number,
            ))

        elif el_type in ("NarrativeText", "Text", "FigureCaption", "Header", "Footer"):
            if in_list:
                nodes.append(TreeNode(
                    node_type="list",
                    text="\n".join(current_list_lines),
                    page_number=last_page_number,
                ))
                current_list_lines = []
                in_list = False
            nodes.append(TreeNode(
                node_type="paragraph",
                text=text,
                page_number=last_page_number,
            ))

        else:
            if in_list:
                nodes.append(TreeNode(
                    node_type="list",
                    text="\n".join(current_list_lines),
                    page_number=last_page_number,
                ))
                current_list_lines = []
                in_list = False
            nodes.append(TreeNode(
                node_type="paragraph",
                text=text,
                page_number=last_page_number,
            ))

    if in_list and current_list_lines:
        nodes.append(TreeNode(node_type="list", text="\n".join(current_list_lines), page_number=last_page_number))

    title: str | None = None
    for node in nodes:
        if node.node_type == "heading" and node.heading_level == 1:
            title = node.text
            break

    return DocumentTree(nodes=nodes, title=title)


def _analyze_from_text(text: str) -> DocumentTree:
    """Build DocumentTree by regex-parsing raw markdown-like text."""
    if not text.strip():
        return DocumentTree()

    lines = text.splitlines()
    nodes: list[TreeNode] = []
    i = 0
    in_code = False
    code_fence = ""
    code_lines: list[str] = []
    current_block: list[str] = []
    current_type = "paragraph"

    def _flush_block() -> None:
        nonlocal current_block, current_type
        if not current_block:
            return
        block_text = "\n".join(current_block).strip()
        if not block_text:
            current_block = []
            current_type = "paragraph"
            return
        nodes.append(TreeNode(node_type=current_type, text=block_text))
        current_block = []
        current_type = "paragraph"

    while i < len(lines):
        line = lines[i]

        if in_code:
            fence, _ = _is_code_fence(line)
            if fence and line.strip().startswith(code_fence):
                # End of code block
                code_lines.append(line)
                _flush_block()
                nodes.append(TreeNode(node_type="code", text="\n".join(code_lines)))
                code_lines = []
                in_code = False
                code_fence = ""
                i += 1
                continue
            code_lines.append(line)
            i += 1
            continue

        fence, fence_marker = _is_code_fence(line)
        if fence:
            _flush_block()
            in_code = True
            code_fence = fence_marker
            code_lines = [line]
            i += 1
            continue

        is_h, h_level, h_text = _is_heading(line)
        if is_h:
            _flush_block()
            nodes.append(TreeNode(node_type="heading", text=h_text, heading_level=h_level))
            i += 1
            continue

        if _is_table_row(line):
            # Collect table rows
            if current_block and current_type != "table":
                _flush_block()
            if not current_block:
                current_type = "table"
            current_block.append(line)
            i += 1
            continue

        if _is_list_item(line):
            if current_block and current_type != "list":
                _flush_block()
            if not current_block:
                current_type = "list"
            current_block.append(line)
            i += 1
            continue

        if line.strip() == "":
            _flush_block()
            i += 1
            continue

        # Regular paragraph line
        if current_block and current_type not in ("paragraph", "list", "table"):
            _flush_block()
        if not current_block:
            current_type = "paragraph"
        current_block.append(line)
        i += 1

    _flush_block()

    title: str | None = None
    for node in nodes:
        if node.node_type == "heading" and node.heading_level == 1:
            title = node.text
            break

    return DocumentTree(nodes=nodes, title=title)


def analyze(parsed: ParsedDocument) -> DocumentTree:
    if parsed.elements:
        return _analyze_from_elements(parsed.elements)
    return _analyze_from_text(parsed.text)
