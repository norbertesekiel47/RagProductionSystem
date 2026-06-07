from __future__ import annotations

import pytest
import tiktoken


class TestStructureChunker:
    @pytest.fixture
    def encoder(self):
        return tiktoken.get_encoding("cl100k_base")

    def test_table_chunk_is_atomic(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        table_text = "| State | Weeks |\n|-------|-------|\n| CA    | 16    |\n| TX    | 12    |"
        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="Parental Leave", heading_level=2),
            TreeNode(node_type="table", text=table_text),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        table_chunks = [c for c in chunks if c.chunk_type == "table"]
        assert len(table_chunks) == 1
        assert table_chunks[0].text == table_text
        assert table_chunks[0].section_heading == "Parental Leave"
        assert "CA" in table_chunks[0].text
        assert "TX" in table_chunks[0].text

    def test_heading_inheritance_h2(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="Main Title", heading_level=1),
            TreeNode(node_type="heading", text="Section A", heading_level=2),
            TreeNode(node_type="paragraph", text="Paragraph in section A. It has two sentences."),
            TreeNode(node_type="heading", text="Section B", heading_level=2),
            TreeNode(node_type="paragraph", text="Paragraph in section B. Another sentence here."),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        for c in chunks:
            assert c.section_heading is not None
            assert c.section_heading != ""

        a_chunks = [c for c in chunks if "Section A" in c.section_heading]
        b_chunks = [c for c in chunks if "Section B" in c.section_heading]
        assert len(a_chunks) >= 1
        assert len(b_chunks) >= 1

    def test_no_cross_section_bleed(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="H1", heading_level=1),
            TreeNode(node_type="heading", text="Sec1", heading_level=2),
            TreeNode(node_type="paragraph", text="Text one."),
            TreeNode(node_type="heading", text="Sec2", heading_level=2),
            TreeNode(node_type="paragraph", text="Text two."),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        sec1_chunks = [c for c in chunks if c.section_heading == "Sec1"]
        sec2_chunks = [c for c in chunks if c.section_heading == "Sec2"]
        assert len(sec1_chunks) >= 1
        assert len(sec2_chunks) >= 1
        assert "Text two" not in " ".join(c.text for c in sec1_chunks)
        assert "Text one" not in " ".join(c.text for c in sec2_chunks)

    def test_fallback_heading_when_no_headings(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        tree = DocumentTree(nodes=[
            TreeNode(node_type="paragraph", text="Just some prose."),
            TreeNode(node_type="paragraph", text="More prose here."),
        ])
        chunks = chunk_tree(tree, fallback_heading="my_doc")

        assert len(chunks) >= 1
        for c in chunks:
            assert c.section_heading == "my_doc"

    def test_boundary_sentence_start_and_end(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        # Create a long paragraph with clear sentence boundaries
        sentences = [f"This is sentence number {i} in a long document for testing. " for i in range(200)]
        text = "".join(sentences)
        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="Long Section", heading_level=2),
            TreeNode(node_type="paragraph", text=text),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        # There should be multiple chunks
        para_chunks = [c for c in chunks if c.chunk_type == "paragraph"]
        assert len(para_chunks) > 1

        # Every chunk text should start with a capital letter (sentence boundary)
        # and end with terminal punctuation when avoidable
        for c in para_chunks:
            stripped = c.text.strip()
            # Should start with capital letter (first char of sentence)
            assert stripped[0].isupper(), f"Chunk starts mid-sentence: {stripped[:50]}..."
            # Should end with terminal punctuation
            assert stripped[-1] in ".!?", f"Chunk ends mid-clause: ...{stripped[-50:]}"

    def test_contiguous_chunk_indices(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        sentences = [f"Sentence {i} has enough words. " for i in range(100)]
        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="H", heading_level=1),
            TreeNode(node_type="paragraph", text="".join(sentences)),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        indices = [c.chunk_index for c in chunks]
        assert indices == list(range(len(chunks)))

    def test_table_not_split_even_when_long(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        # Build a large table
        rows = ["| Col | Val |"] + ["|------|------|"] + [f"| Row{i} | {i} |" for i in range(100)]
        table_text = "\n".join(rows)
        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="Big Table", heading_level=2),
            TreeNode(node_type="table", text=table_text),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        table_chunks = [c for c in chunks if c.chunk_type == "table"]
        assert len(table_chunks) == 1
        assert table_chunks[0].text == table_text

    def test_short_paragraph_single_chunk(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="H", heading_level=1),
            TreeNode(node_type="paragraph", text="A single short paragraph with a few sentences. Nothing more."),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        assert len(chunks) == 1
        assert chunks[0].chunk_type == "paragraph"
        assert chunks[0].text == "A single short paragraph with a few sentences. Nothing more."
        assert chunks[0].token_count == len(encoder.encode(chunks[0].text))

    def test_chunk_target_size(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        sentences = [f"This is sentence number {i} in a long document. " for i in range(300)]
        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="H", heading_level=1),
            TreeNode(node_type="paragraph", text="".join(sentences)),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        para_chunks = [c for c in chunks if c.chunk_type == "paragraph"]
        # All but last should be near target (384)
        for i, chunk in enumerate(para_chunks[:-1]):
            assert 256 <= chunk.token_count <= 512, (
                f"Chunk {i} has {chunk.token_count} tokens, expected 256-512"
            )

    def test_list_chunk_type(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="H", heading_level=1),
            TreeNode(node_type="list", text="- Item one\n- Item two\n- Item three"),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        list_chunks = [c for c in chunks if c.chunk_type == "list"]
        assert len(list_chunks) >= 1
        assert "Item one" in list_chunks[0].text

    def test_frontmatter_paragraph_gets_frontmatter_chunk_type(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="Refund Policy", heading_level=1),
            TreeNode(node_type="paragraph", text="Department: Finance\nAccess Level: all_employees"),
            TreeNode(node_type="heading", text="Overview", heading_level=2),
            TreeNode(
                node_type="paragraph",
                text="AcmeCorp offers a 30-day refund window for all standard product purchases.",
            ),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        frontmatter_chunks = [c for c in chunks if c.chunk_type == "frontmatter"]
        assert len(frontmatter_chunks) == 1
        assert "Department: Finance" in frontmatter_chunks[0].text
        assert frontmatter_chunks[0].section_heading == "Refund Policy"

        # Non-frontmatter paragraph chunks should end with terminal punctuation
        para_chunks = [c for c in chunks if c.chunk_type in ("paragraph", "list")]
        for c in para_chunks:
            stripped = c.text.rstrip()
            assert stripped[-1] in ".!?", f"Chunk ends with non-punctuation: {stripped[-30:]!r}"

    def test_frontmatter_skipped_for_prose_with_colons(self, encoder):
        from app.ingestion.chunker.structure_chunker import chunk_tree
        from app.ingestion.structure import DocumentTree, TreeNode

        tree = DocumentTree(nodes=[
            TreeNode(node_type="heading", text="H", heading_level=1),
            TreeNode(node_type="paragraph", text="Note: This is important. Also: watch out."),
        ])
        chunks = chunk_tree(tree, fallback_heading="fallback")

        para_chunks = [c for c in chunks if c.chunk_type == "paragraph"]
        assert len(para_chunks) >= 1
        assert "Note: This is important" in para_chunks[0].text
