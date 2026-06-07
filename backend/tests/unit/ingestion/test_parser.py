from __future__ import annotations

import os
import tempfile

import pytest


class TestParser:
    def test_parse_markdown_file(self):
        from app.ingestion.parser import parse_file

        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Title\n\nThis is a paragraph.\n\nAnother paragraph.\n")
            path = f.name

        try:
            result = parse_file(path)
            assert "Title" in result.text or "paragraph" in result.text
            assert len(result.text) > 0
            assert result.source_type in ("markdown", "md")
        finally:
            os.unlink(path)

    def test_parse_text_file(self):
        from app.ingestion.parser import parse_file

        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            f.write("Plain text content here.\n")
            path = f.name

        try:
            result = parse_file(path)
            assert "Plain text content here" in result.text
            assert len(result.text) > 0
        finally:
            os.unlink(path)

    def test_parse_nonexistent_file_raises(self):
        from app.ingestion.parser import ParseError, parse_file

        with pytest.raises(ParseError):
            parse_file("/tmp/nonexistent_file_12345.xyz")

    def test_parse_empty_file_raises(self):
        from app.ingestion.parser import ParseError, parse_file

        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            path = f.name

        try:
            with pytest.raises(ParseError):
                parse_file(path)
        finally:
            os.unlink(path)
