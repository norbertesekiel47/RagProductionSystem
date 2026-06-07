from __future__ import annotations

from app.api.routes.query import (
    _build_grounded_prompt,
    _count_tokens_approx,
    _extract_citations_from_answer,
)


def test_count_tokens_approx():
    assert _count_tokens_approx("hello world") == 2
    assert _count_tokens_approx("") == 0
    assert _count_tokens_approx("   ") == 0
    long = "word " * 2500
    assert _count_tokens_approx(long) == 2500


def test_build_grounded_prompt_includes_query():
    chunks = [
        {"section_heading": "Overview", "text": "AcmeCorp offers a 30-day refund."},
    ]
    prompt = _build_grounded_prompt("What is the refund policy?", chunks)
    assert "What is the refund policy?" in prompt
    assert "[1] Overview" in prompt
    assert "30-day refund" in prompt


def test_build_grounded_prompt_multiple_chunks():
    chunks = [
        {"section_heading": "A", "text": "Text A"},
        {"section_heading": "B", "text": "Text B"},
    ]
    prompt = _build_grounded_prompt("Q", chunks)
    assert "[1] A" in prompt
    assert "[2] B" in prompt


def test_extract_citations_with_markers():
    chunks = [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "document_filename": "f1.md",
            "section_heading": "H1",
            "page_number": 1,
            "version": 2,
            "access_level": "all_employees",
        },
        {
            "chunk_id": "c2",
            "document_id": "d2",
            "document_filename": "f2.md",
            "section_heading": "H2",
            "page_number": None,
            "version": 1,
            "access_level": "engineering",
        },
    ]
    answer = "According to [1] and [2], the policy is clear."
    citations = _extract_citations_from_answer(answer, chunks)
    assert len(citations) == 2
    assert citations[0].chunk_id == "c1"
    assert citations[1].chunk_id == "c2"
    assert citations[0].version == 2
    assert citations[1].page_number is None
    assert citations[1].access_level == "engineering"


def test_extract_citations_no_markers_fallback():
    chunks = [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "document_filename": "f1.md",
            "section_heading": "H1",
            "page_number": None,
            "version": 1,
            "access_level": "all_employees",
        },
    ]
    answer = "The policy is clear."
    citations = _extract_citations_from_answer(answer, chunks)
    assert len(citations) == 1
    assert citations[0].chunk_id == "c1"


def test_extract_citations_no_duplicates():
    chunks = [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "document_filename": "f1.md",
            "section_heading": "H1",
            "page_number": None,
            "version": 1,
            "access_level": None,
        },
    ]
    answer = "See [1] and again [1]."
    citations = _extract_citations_from_answer(answer, chunks)
    assert len(citations) == 1


def test_extract_citations_out_of_range_markers_ignored():
    chunks = [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "document_filename": "f1.md",
            "section_heading": "H1",
            "page_number": None,
            "version": 1,
            "access_level": "all_employees",
        },
    ]
    answer = "See [1] and [99]."
    citations = _extract_citations_from_answer(answer, chunks)
    assert len(citations) == 1
    assert citations[0].chunk_id == "c1"
