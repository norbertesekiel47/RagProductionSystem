from __future__ import annotations

from app.ingestion.parser import ParsedDocument
from app.ingestion.structure import analyze


class TestStructureAnalyzer:
    def test_analyze_empty_text(self):
        parsed = ParsedDocument(text="", source_type="markdown")
        tree = analyze(parsed)
        assert tree.nodes == []
        assert tree.title is None

    def test_analyze_single_heading(self):
        parsed = ParsedDocument(text="# Title\n\nSome body text.", source_type="markdown")
        tree = analyze(parsed)
        assert len(tree.nodes) == 2
        assert tree.nodes[0].node_type == "heading"
        assert tree.nodes[0].heading_level == 1
        assert tree.nodes[0].text == "Title"
        assert tree.nodes[1].node_type == "paragraph"
        assert tree.nodes[1].text == "Some body text."
        assert tree.title == "Title"

    def test_analyze_heading_hierarchy(self):
        text = """# Main Title

First paragraph.

## Section A

Paragraph in A.

### Subsection A1

Deep paragraph.

## Section B

Paragraph in B.
"""
        parsed = ParsedDocument(text=text, source_type="markdown")
        tree = analyze(parsed)

        headings = [n for n in tree.nodes if n.node_type == "heading"]
        assert len(headings) == 4
        assert headings[0].heading_level == 1
        assert headings[0].text == "Main Title"
        assert headings[1].heading_level == 2
        assert headings[1].text == "Section A"
        assert headings[2].heading_level == 3
        assert headings[2].text == "Subsection A1"
        assert headings[3].heading_level == 2
        assert headings[3].text == "Section B"

    def test_analyze_detects_table(self):
        text = """# Doc

Some intro.

| Col1 | Col2 |
|------|------|
| A    | B    |
| C    | D    |

After table.
"""
        parsed = ParsedDocument(text=text, source_type="markdown")
        tree = analyze(parsed)

        types = [n.node_type for n in tree.nodes]
        assert "table" in types
        table_nodes = [n for n in tree.nodes if n.node_type == "table"]
        assert len(table_nodes) == 1
        assert "A" in table_nodes[0].text
        assert "B" in table_nodes[0].text
        assert "|" in table_nodes[0].text

    def test_analyze_detects_list(self):
        text = """# Doc

- Item one
- Item two
- Item three

After list.
"""
        parsed = ParsedDocument(text=text, source_type="markdown")
        tree = analyze(parsed)

        types = [n.node_type for n in tree.nodes]
        assert "list" in types
        list_nodes = [n for n in tree.nodes if n.node_type == "list"]
        assert len(list_nodes) == 1
        assert "Item one" in list_nodes[0].text
        assert "Item two" in list_nodes[0].text

    def test_analyze_detects_code_block(self):
        text = """# Doc

```python
def hello():
    print("world")
```

After code.
"""
        parsed = ParsedDocument(text=text, source_type="markdown")
        tree = analyze(parsed)

        types = [n.node_type for n in tree.nodes]
        assert "code" in types
        code_nodes = [n for n in tree.nodes if n.node_type == "code"]
        assert len(code_nodes) == 1
        assert "def hello():" in code_nodes[0].text

    def test_analyze_mixed_content(self):
        text = """# HR Policy

## Parental Leave

Eligibility info.

| State | Weeks |
|-------|-------|
| CA    | 16    |

### Benefits

- Healthcare
- PTO

After all.
"""
        parsed = ParsedDocument(text=text, source_type="markdown")
        tree = analyze(parsed)

        types = [n.node_type for n in tree.nodes]
        assert types == [
            "heading", "heading", "paragraph", "table", "heading", "list", "paragraph"
        ]
        assert tree.title == "HR Policy"

    def test_analyze_no_headings(self):
        parsed = ParsedDocument(
            text="Just some prose.\n\nAnother paragraph.", source_type="markdown"
        )
        tree = analyze(parsed)

        assert tree.title is None
        assert len(tree.nodes) == 2
        assert all(n.node_type == "paragraph" for n in tree.nodes)

    def test_analyze_heading_with_hash_in_text(self):
        parsed = ParsedDocument(text="# C# Programming\n\nContent.", source_type="markdown")
        tree = analyze(parsed)
        assert tree.nodes[0].node_type == "heading"
        assert tree.nodes[0].text == "C# Programming"
