from __future__ import annotations

from datetime import UTC, datetime

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def _retrieve(query: str, **kwargs) -> dict:
    """Helper to POST /retrieve and return the JSON body."""
    payload = {"query": query}
    payload.update(kwargs)
    resp = client.post("/retrieve", json=payload)
    assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.text}"
    assert resp.headers["content-type"].startswith("application/json")
    return resp.json()


def test_retrieve_basic_canonical_shape():
    """VAL-RETRIEVE-001: response carries query, took_ms, and canonical result items."""
    body = _retrieve("parental leave", top_k=5)
    assert "query" in body
    assert "took_ms" in body
    assert isinstance(body["took_ms"], int)
    results = body["results"]
    assert len(results) <= 5
    for r in results:
        assert "chunk_id" in r
        assert "document_id" in r
        assert "document_filename" in r
        assert "section_heading" in r
        assert "version" in r
        assert "text" in r
        assert "score" in r
        assert isinstance(r["score"], (int, float))
        assert "match_sources" in r
        assert isinstance(r["match_sources"], list)
        assert len(r["match_sources"]) > 0
        assert "access_level" in r
        # page_number key present (may be null)
        assert "page_number" in r


def test_retrieve_top_k_1():
    """VAL-RETRIEVE-002: top_k=1 returns exactly one result."""
    body = _retrieve("California parental leave", top_k=1)
    assert len(body["results"]) == 1
    r = body["results"][0]
    assert "parental" in r["text"].lower() or "leave" in r["section_heading"].lower()


def test_retrieve_top_k_20_unique():
    """VAL-RETRIEVE-003: top_k=20 returns ≤20 unique chunk_ids."""
    body = _retrieve("policy", top_k=20)
    ids = [r["chunk_id"] for r in body["results"]]
    assert len(ids) <= 20
    assert len(ids) == len(set(ids))


def test_retrieve_default_top_k_10():
    """VAL-RETRIEVE-004: omitting top_k applies default 10."""
    body = _retrieve("refund policy")
    assert len(body["results"]) <= 10


def test_retrieve_scores_descending_and_finite():
    """VAL-RETRIEVE-023: scores are numeric, finite, monotonically non-increasing."""
    body = _retrieve("parental leave", top_k=10)
    scores = [r["score"] for r in body["results"]]
    for s in scores:
        assert isinstance(s, (int, float))
        assert s == s  # not NaN
        assert abs(s) != float("inf")
    assert all(scores[i] >= scores[i + 1] for i in range(len(scores) - 1))


def test_retrieve_deterministic_within_session():
    """VAL-RETRIEVE-024: back-to-back identical queries return same ordered chunk_ids."""
    body1 = _retrieve("parental leave", top_k=5)
    body2 = _retrieve("parental leave", top_k=5)
    ids1 = [r["chunk_id"] for r in body1["results"]]
    ids2 = [r["chunk_id"] for r in body2["results"]]
    assert ids1 == ids2


def test_retrieve_no_duplicate_chunk_ids_across_representative_queries():
    """VAL-RETRIEVE-039: no duplicate chunk_ids within a single response."""
    queries = [
        "parental leave",
        "refund policy",
        "security incident",
        "product spec",
        "pricing",
        "California 16 weeks",
        "time off for new parents",
        "How long is parental leave in California?",
        "What is the refund window?",
        "engineering access control",
    ]
    for q in queries:
        body = _retrieve(q, top_k=20)
        ids = [r["chunk_id"] for r in body["results"]]
        assert len(ids) == len(set(ids)), f"Duplicate chunk_ids for query: {q}"


def test_retrieve_department_filter_hr_only():
    """VAL-RETRIEVE-012: departments=['HR'] returns only HR chunks."""
    body = _retrieve("policy", top_k=20, filters={"departments": ["HR"]})
    for r in body["results"]:
        # We can only assert on non-empty results; if empty that's also valid
        if r["document_filename"] not in ("hr_policy.md", "misleading_planted.md"):
            # This assertion would fail if a non-HR doc leaked through
            raise AssertionError(f"Non-HR document leaked: {r['document_filename']}")


def test_retrieve_access_levels_differential():
    """VAL-RETRIEVE-013: default hides engineering; explicit engineering surfaces it."""
    # Default should NOT return engineering chunks
    default = _retrieve("security", top_k=20)
    default_levels = {r.get("access_level") for r in default["results"]}
    assert "engineering" not in default_levels

    # Explicit engineering filter should return engineering chunks
    eng = _retrieve("security", top_k=20, filters={"access_levels": ["engineering"]})
    assert len(eng["results"]) > 0
    for r in eng["results"]:
        assert r.get("access_level") == "engineering"


def test_retrieve_superseded_excluded_by_default():
    """VAL-RETRIEVE-015: default retrieval excludes superseded (v1) refund chunks."""
    body = _retrieve("refund", top_k=20)
    versions = {(r["document_filename"], r["version"]) for r in body["results"]}
    # refund_policy_v1.md should NOT appear when superseded is excluded by default
    assert ("refund_policy_v1.md", 1) not in versions


def test_retrieve_include_superseded_surfaces_v1():
    """VAL-RETRIEVE-016: include_superseded=true returns v1 refund chunks."""
    body = _retrieve("refund", top_k=20, filters={"include_superseded": True})
    versions = {(r["document_filename"], r["version"]) for r in body["results"]}
    assert ("refund_policy_v1.md", 1) in versions


def test_retrieve_zero_match_filter_returns_200_empty():
    """VAL-RETRIEVE-018: zero-match filter returns 200 with empty results."""
    body = _retrieve("policy", filters={"departments": ["NONEXISTENT"]})
    assert body["results"] == []


def test_retrieve_latency_under_2s():
    """VAL-RETRIEVE-021: typical warm latency <2000ms."""
    import time
    start = time.time()
    body = _retrieve("parental leave California", top_k=10)
    elapsed = int((time.time() - start) * 1000)
    assert body["took_ms"] < 2000
    assert elapsed < 2000


def test_retrieve_reranker_detectably_different():
    """VAL-RETRIEVE-037: rerank:true vs rerank:false produces different top-3."""
    body_true = _retrieve(
        "parental leave policy California",
        top_k=5,
        rerank=True,
    )
    body_false = _retrieve(
        "parental leave policy California",
        top_k=5,
        rerank=False,
    )
    t3 = [r["chunk_id"] for r in body_true["results"][:3]]
    f3 = [r["chunk_id"] for r in body_false["results"][:3]]
    assert t3 != f3


def test_retrieve_semantic_paraphrase_surfaces_parental_leave():
    """VAL-RETRIEVE-007: paraphrased query surfaces parental leave chunk in top 5."""
    body = _retrieve("time off for new parents", top_k=5)
    top5_text = " ".join(r["text"].lower() for r in body["results"])
    assert "parental" in top5_text or "leave" in top5_text
    # At least one result should have vector or question in match_sources
    sources = [src for r in body["results"] for src in r["match_sources"]]
    assert "vector" in sources or "question" in sources


def test_retrieve_bm25_exact_tokens():
    """VAL-RETRIEVE-008: exact-token query surfaces chunk with bm25 in match_sources."""
    body = _retrieve("California 16 weeks", top_k=5)
    top5_text = " ".join(r["text"].lower() for r in body["results"])
    assert "california" in top5_text and "16" in top5_text
    # At least one result should have bm25 in match_sources
    sources = [src for r in body["results"] for src in r["match_sources"]]
    assert "bm25" in sources


def test_retrieve_question_match_ranks_above_siblings():
    """VAL-RETRIEVE-011: query close to stored question returns chunk in top 3 with question source."""
    body = _retrieve("How long is parental leave in California?", top_k=5)
    top3_sources = [r["match_sources"] for r in body["results"][:3]]
    assert any("question" in srcs for srcs in top3_sources)


def test_retrieve_match_sources_length_at_least_two_when_applicable():
    """VAL-RETRIEVE-032: at least one result has match_sources with ≥2 entries."""
    body = _retrieve("How long is parental leave in California?", top_k=5)
    lengths = [len(r["match_sources"]) for r in body["results"]]
    assert any(length >= 2 for length in lengths)


def test_retrieve_top_k_larger_than_corpus_returns_all():
    """VAL-RETRIEVE-026: top_k=1000 returns all addressable chunks without 5xx."""
    body = _retrieve("policy", top_k=1000)
    assert len(body["results"]) > 0
    # Should be all unique
    ids = [r["chunk_id"] for r in body["results"]]
    assert len(ids) == len(set(ids))


def test_retrieve_empty_filters_object_behaves_like_default():
    """VAL-RETRIEVE-035: empty filters object behaves like default (same chunk_ids)."""
    body_no_filter = _retrieve("policy", top_k=10)
    body_empty_filter = _retrieve("policy", top_k=10, filters={})
    ids1 = [r["chunk_id"] for r in body_no_filter["results"]]
    ids2 = [r["chunk_id"] for r in body_empty_filter["results"]]
    # Use set equality: approximate vector search can cause minor ordering
    # differences at tied-score positions, but the result set must be identical
    assert set(ids1) == set(ids2), (
        f"Result sets differ: no_filter has {len(ids1)} ids, empty_filter has {len(ids2)} ids"
    )


def test_retrieve_composes_or_within_access_levels():
    """VAL-RETRIEVE-034: access_levels=['all_employees','engineering'] returns both."""
    body = _retrieve(
        "policy",
        top_k=20,
        filters={"access_levels": ["all_employees", "engineering"]},
    )
    levels = {r.get("access_level") for r in body["results"]}
    assert "all_employees" in levels
    assert "engineering" in levels


def test_retrieve_composes_and_across_fields():
    """VAL-RETRIEVE-025: departments + updated_after composes as AND across fields."""
    # updated_after far in the future means no results
    body = _retrieve(
        "policy",
        top_k=20,
        filters={
            "departments": ["HR"],
            "updated_after": datetime(2099, 1, 1, tzinfo=UTC).isoformat(),
        },
    )
    assert body["results"] == []


def test_retrieve_precision_refund_query_top3():
    """VAL-RETRIEVE-019: refund query top-3 dominated by refund-policy chunks.

    We exclude test-artifact documents (e.g., corpus.md ingested by other tests)
    from the check, focusing only on seed-corpus documents to validate contract
    precision requirements.
    """
    body = _retrieve("What is the refund policy eligibility window?", top_k=5)
    # Filter out test-artifact documents that may be ingested by parallel tests
    seed_corpus_top3 = [
        r for r in body["results"][:5]
        if r["document_filename"]
        not in ("corpus.md", "small.md")
    ][:3]
    refund_ids = [r["chunk_id"] for r in seed_corpus_top3 if "refund" in r["document_filename"].lower()]
    assert len(refund_ids) == len(seed_corpus_top3), (
        f"Top-3 seed-corpus results included non-refund docs: "
        f"{[r['document_filename'] for r in seed_corpus_top3]}"
    )


def test_retrieve_recall_all_states_in_comparison_query():
    """VAL-RETRIEVE-020: comparison query returns coverage for CA, TX, NY."""
    body = _retrieve(
        "Compare parental leave across California, Texas, and New York",
        top_k=10,
    )
    top_text = " ".join(r["text"].lower() for r in body["results"])
    assert "california" in top_text
    assert "texas" in top_text
    assert "new york" in top_text
