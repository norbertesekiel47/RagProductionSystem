from __future__ import annotations

import os
import tempfile
import uuid

import psycopg
import pytest
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def _get_first_chunk_id(doc_id: str) -> str | None:
    """Get the first chunk id for a document using direct psycopg."""
    conn = psycopg.connect("postgresql://rag:rag@localhost:5434/rag")
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM chunks WHERE document_id = %s ORDER BY chunk_index LIMIT 1",
                (doc_id,),
            )
            row = cur.fetchone()
            return str(row[0]) if row else None
    finally:
        conn.close()


def _cleanup_doc(doc_id: str) -> None:
    """Remove document and all its chunks by id using direct psycopg."""
    conn = psycopg.connect("postgresql://rag:rag@localhost:5434/rag")
    try:
        with conn.cursor() as cur:
            # Delete chunk questions for chunks of this document
            cur.execute(
                "DELETE FROM chunk_questions WHERE chunk_id IN ("
                "SELECT id FROM chunks WHERE document_id = %s"
                ")",
                (doc_id,),
            )
            # Delete chunks
            cur.execute("DELETE FROM chunks WHERE document_id = %s", (doc_id,))
            # Delete document
            cur.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def refund_v1_path():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(
            "# Refund Policy v1\n\n"
            "Department: Finance\n"
            "Access Level: all_employees\n\n"
            "## Overview\n\n"
            "AcmeCorp offers a 30-day refund window.\n\n"
            "## Eligibility\n\n"
            "- Purchase must be made directly through AcmeCorp.\n"
            "- Item must be returned in original packaging.\n"
        )
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def refund_v2_path():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(
            "# Refund Policy v2\n\n"
            "Department: Finance\n"
            "Access Level: all_employees\n\n"
            "## Overview\n\n"
            "AcmeCorp offers a 60-day refund window.\n\n"
            "## Eligibility\n\n"
            "- Purchase must be made directly through AcmeCorp.\n"
            "- Item must be returned in original packaging.\n"
            "- Proof of purchase is required.\n"
        )
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def security_policy_path():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(
            "# Security Policy\n\n"
            "Department: Engineering\n"
            "Access Level: engineering\n\n"
            "## Incident Response\n\n"
            "All incidents must be reported within 15 minutes.\n\n"
            "## Severity Levels\n\n"
            "- P1: Data breach or active exploitation.\n"
            "- P2: Vulnerability with proven exploit path.\n"
        )
        path = f.name
    yield path
    os.unlink(path)


class TestVersionAsInteger:
    def test_ingested_document_version_is_int(self, refund_v1_path):
        with open(refund_v1_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("refund_v1.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            resp = client.get(f"/documents/{doc_id}")
            assert resp.status_code == 200
            body = resp.json()
            assert isinstance(body["version"], int)
            assert body["version"] == 1
        finally:
            _cleanup_doc(doc_id)

    def test_chunk_version_is_int(self, refund_v1_path):
        with open(refund_v1_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("refund_v1.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            chunk_id = _get_first_chunk_id(doc_id)
            assert chunk_id is not None

            resp = client.get(f"/chunks/{chunk_id}")
            assert resp.status_code == 200
            body = resp.json()
            assert isinstance(body["version"], int)
            assert body["version"] == 1
        finally:
            _cleanup_doc(doc_id)


class TestVersionChain:
    def test_v1_superseded_by_v2(self, refund_v1_path, refund_v2_path):
        source_uri = f"refund_policy_{uuid.uuid4().hex[:8]}.md"
        with open(refund_v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v1.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v1_id = resp.json()["document_id"]

        with open(refund_v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v2_id = resp.json()["document_id"]

        try:
            resp = client.get(f"/documents/{v1_id}")
            assert resp.status_code == 200
            v1_body = resp.json()
            assert v1_body["superseded_by"] == v2_id
            assert v1_body["version"] == 1

            resp = client.get(f"/documents/{v2_id}")
            assert resp.status_code == 200
            v2_body = resp.json()
            assert v2_body["superseded_by"] is None
            assert v2_body["version"] == 2
        finally:
            _cleanup_doc(v1_id)
            _cleanup_doc(v2_id)

    def test_default_documents_list_excludes_superseded(self, refund_v1_path, refund_v2_path):
        source_uri = f"refund_policy_{uuid.uuid4().hex[:8]}.md"
        with open(refund_v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v1.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v1_id = resp.json()["document_id"]

        with open(refund_v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v2_id = resp.json()["document_id"]

        try:
            resp = client.get("/documents?limit=100")
            assert resp.status_code == 200
            body = resp.json()
            ids = [item["id"] for item in body["items"]]
            assert v2_id in ids
            assert v1_id not in ids
        finally:
            _cleanup_doc(v1_id)
            _cleanup_doc(v2_id)

    def test_documents_list_with_include_superseded(self, refund_v1_path, refund_v2_path):
        source_uri = f"refund_policy_{uuid.uuid4().hex[:8]}.md"
        with open(refund_v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v1.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v1_id = resp.json()["document_id"]

        with open(refund_v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v2_id = resp.json()["document_id"]

        try:
            resp = client.get("/documents?include_superseded=true&limit=100")
            assert resp.status_code == 200
            body = resp.json()
            ids = [item["id"] for item in body["items"]]
            assert v1_id in ids
            assert v2_id in ids
        finally:
            _cleanup_doc(v1_id)
            _cleanup_doc(v2_id)

    def test_get_document_returns_version_chain(self, refund_v1_path, refund_v2_path):
        source_uri = f"refund_policy_{uuid.uuid4().hex[:8]}.md"
        with open(refund_v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v1.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v1_id = resp.json()["document_id"]

        with open(refund_v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v2_id = resp.json()["document_id"]

        try:
            resp = client.get(f"/documents/{v2_id}")
            assert resp.status_code == 200
            body = resp.json()
            assert "version_chain" in body
            chain = body["version_chain"]
            assert len(chain) == 2
            assert chain[0]["id"] == v1_id
            assert chain[0]["version"] == 1
            assert chain[0]["superseded_by"] == v2_id
            assert chain[1]["id"] == v2_id
            assert chain[1]["version"] == 2
            assert chain[1]["superseded_by"] is None

            resp = client.get(f"/documents/{v1_id}")
            assert resp.status_code == 200
            body = resp.json()
            chain = body["version_chain"]
            assert len(chain) == 2
            assert chain[0]["id"] == v1_id
            assert chain[1]["id"] == v2_id
        finally:
            _cleanup_doc(v1_id)
            _cleanup_doc(v2_id)

    def test_idempotent_reingest_v2_no_corruption(self, refund_v1_path, refund_v2_path):
        source_uri = f"refund_policy_{uuid.uuid4().hex[:8]}.md"
        with open(refund_v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v1.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v1_id = resp.json()["document_id"]

        with open(refund_v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v2_id = resp.json()["document_id"]

        with open(refund_v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        re_v2_id = resp.json()["document_id"]

        try:
            assert re_v2_id == v2_id
            resp = client.get(f"/documents/{v2_id}")
            assert resp.status_code == 200
            body = resp.json()
            assert body["superseded_by"] is None
            resp = client.get(f"/documents/{v1_id}")
            assert resp.status_code == 200
            v1_body = resp.json()
            assert v1_body["superseded_by"] == v2_id
        finally:
            _cleanup_doc(v1_id)
            _cleanup_doc(v2_id)


class TestFrontmatterExtraction:
    def test_frontmatter_department_access_level(self, security_policy_path):
        with open(security_policy_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("security.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            resp = client.get(f"/documents/{doc_id}")
            assert resp.status_code == 200
            body = resp.json()
            assert body["department"] == "Engineering"
            assert body["access_level"] == "engineering"

            chunk_id = _get_first_chunk_id(doc_id)
            assert chunk_id is not None
            resp = client.get(f"/chunks/{chunk_id}?access_levels=engineering")
            assert resp.status_code == 200
            chunk_body = resp.json()
            assert chunk_body["department"] == "Engineering"
            assert chunk_body["access_level"] == "engineering"
        finally:
            _cleanup_doc(doc_id)

    def test_default_access_level_all_employees(self):
        uid = uuid.uuid4().hex[:8]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(f"# No Frontmatter {uid}\n\nThis is a test document ({uid}).\n")
            path = f.name
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": (f"no_frontmatter_{uid}.md", f, "text/markdown")})
            assert resp.status_code == 200
            doc_id = resp.json()["document_id"]
            try:
                resp = client.get(f"/documents/{doc_id}")
                assert resp.status_code == 200
                body = resp.json()
                assert body["access_level"] == "all_employees"
            finally:
                _cleanup_doc(doc_id)
        finally:
            os.unlink(path)


class TestChunkAccessControl:
    def test_chunk_default_access_levels_denied(self, security_policy_path):
        with open(security_policy_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("security.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            chunk_id = _get_first_chunk_id(doc_id)
            assert chunk_id is not None

            resp = client.get(f"/chunks/{chunk_id}")
            assert resp.status_code == 403
            body = resp.json()
            assert "detail" in body
        finally:
            _cleanup_doc(doc_id)

    def test_chunk_explicit_access_levels_allowed(self, security_policy_path):
        with open(security_policy_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("security.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            chunk_id = _get_first_chunk_id(doc_id)
            assert chunk_id is not None

            resp = client.get(f"/chunks/{chunk_id}?access_levels=engineering")
            assert resp.status_code == 200
            body = resp.json()
            assert body["text"] is not None
            assert len(body["text"]) > 0
        finally:
            _cleanup_doc(doc_id)

    def test_chunk_csv_access_levels_allowed(self, security_policy_path):
        with open(security_policy_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("security.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            chunk_id = _get_first_chunk_id(doc_id)
            assert chunk_id is not None

            resp = client.get(f"/chunks/{chunk_id}?access_levels=engineering,all_employees")
            assert resp.status_code == 200
            body = resp.json()
            assert body["text"] is not None
        finally:
            _cleanup_doc(doc_id)

    def test_chunk_all_employees_access_allowed(self):
        uid = uuid.uuid4().hex[:8]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(f"# Public Doc {uid}\n\nThis is public.\n")
            path = f.name
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": (f"public_{uid}.md", f, "text/markdown")})
            assert resp.status_code == 200
            doc_id = resp.json()["document_id"]
            try:
                chunk_id = _get_first_chunk_id(doc_id)
                assert chunk_id is not None

                resp = client.get(f"/chunks/{chunk_id}")
                assert resp.status_code == 200
                body = resp.json()
                assert body["access_level"] == "all_employees"
            finally:
                _cleanup_doc(doc_id)
        finally:
            os.unlink(path)


class TestRetrieveAccessControl:
    def test_retrieve_default_hides_engineering(self, security_policy_path):
        with open(security_policy_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("security.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            resp = client.post("/retrieve", json={"query": "incident response procedure"})
            assert resp.status_code == 200
            body = resp.json()
            for item in body.get("results", []):
                assert item["access_level"] != "engineering"
        finally:
            _cleanup_doc(doc_id)

    def test_retrieve_explicit_access_levels_surfaces_engineering(self, security_policy_path):
        with open(security_policy_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("security.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            resp = client.post(
                "/retrieve",
                json={
                    "query": "incident response procedure",
                    "filters": {"access_levels": ["all_employees", "engineering"]},
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            levels = {item["access_level"] for item in body.get("results", [])}
            assert "engineering" in levels
            for item in body.get("results", []):
                assert item["access_level"] in ["all_employees", "engineering"]
        finally:
            _cleanup_doc(doc_id)

    def test_retrieve_empty_access_levels_default(self, security_policy_path):
        with open(security_policy_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("security.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]
        try:
            resp = client.post(
                "/retrieve",
                json={
                    "query": "incident response procedure",
                    "filters": {"access_levels": []},
                },
            )
            assert resp.status_code in (200, 400, 422)
            if resp.status_code == 200:
                body = resp.json()
                for item in body.get("results", []):
                    assert item["access_level"] != "engineering"
        finally:
            _cleanup_doc(doc_id)

    def test_retrieve_include_archived_surfaces_superseded(self, refund_v1_path, refund_v2_path):
        source_uri = f"refund_policy_{uuid.uuid4().hex[:8]}.md"
        with open(refund_v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v1.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v1_id = resp.json()["document_id"]

        with open(refund_v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v2_id = resp.json()["document_id"]

        try:
            default_resp = client.post(
                "/retrieve",
                json={"query": "refund eligibility window"},
            )
            assert default_resp.status_code == 200
            default_body = default_resp.json()
            default_ids = {r["document_id"] for r in default_body.get("results", [])}

            archived_resp = client.post(
                "/retrieve",
                json={
                    "query": "refund eligibility window",
                    "filters": {"include_archived": True},
                },
            )
            assert archived_resp.status_code == 200
            archived_body = archived_resp.json()
            archived_ids = {r["document_id"] for r in archived_body.get("results", [])}

            assert v2_id in default_ids
            assert v1_id not in default_ids
            assert v1_id in archived_ids
        finally:
            _cleanup_doc(v1_id)
            _cleanup_doc(v2_id)


class TestAccessControlComposesWithVersioning:
    def test_default_scope_zero_from_either_version(self, refund_v1_path, refund_v2_path):
        uid = uuid.uuid4().hex[:8]
        v1_path = tempfile.mktemp(suffix=".md")
        with open(v1_path, "w") as f:
            f.write(
                f"# Security Policy v1 {uid}\n\n"
                f"Department: Engineering\n"
                f"Access Level: engineering\n\n"
                f"## Overview\n\n"
                f"Version 1 security policy ({uid}).\n"
            )
        v2_path = tempfile.mktemp(suffix=".md")
        with open(v2_path, "w") as f:
            f.write(
                f"# Security Policy v2 {uid}\n\n"
                f"Department: Engineering\n"
                f"Access Level: engineering\n\n"
                f"## Overview\n\n"
                f"Version 2 security policy ({uid}).\n"
            )

        source_uri = f"security_policy_{uid}_{uuid.uuid4().hex[:8]}.md"
        with open(v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": (f"sec_v1_{uid}.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        sec_v1_id = resp.json()["document_id"]

        with open(v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": (f"sec_v2_{uid}.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        sec_v2_id = resp.json()["document_id"]

        try:
            resp = client.post(
                "/retrieve",
                json={"query": f"security policy {uid}"},
            )
            assert resp.status_code == 200
            body = resp.json()
            for item in body.get("results", []):
                assert item["access_level"] != "engineering"
                assert item["document_id"] not in (sec_v1_id, sec_v2_id)

            resp = client.post(
                "/retrieve",
                json={
                    "query": f"security policy {uid}",
                    "filters": {"access_levels": ["engineering"]},
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            eng_doc_ids = {item["document_id"] for item in body.get("results", [])}
            for item in body.get("results", []):
                assert item["access_level"] == "engineering"
            assert sec_v2_id in eng_doc_ids
            assert sec_v1_id not in eng_doc_ids

            resp = client.post(
                "/retrieve",
                json={
                    "query": f"security policy {uid}",
                    "filters": {
                        "access_levels": ["engineering"],
                        "include_archived": True,
                    },
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            doc_ids = {item["document_id"] for item in body.get("results", [])}
            assert sec_v1_id in doc_ids
            assert sec_v2_id in doc_ids
        finally:
            _cleanup_doc(sec_v1_id)
            _cleanup_doc(sec_v2_id)
            os.unlink(v1_path)
            os.unlink(v2_path)


class TestV3Chain:
    def test_v1_v2_v3_chain(self, refund_v1_path):
        source_uri = f"refund_policy_{uuid.uuid4().hex[:8]}.md"
        with open(refund_v1_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v1.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v1_id = resp.json()["document_id"]

        v2_path = tempfile.mktemp(suffix=".md")
        with open(v2_path, "w") as f:
            f.write(
                "# Refund Policy v2\n\n"
                "Department: Finance\n"
                "Access Level: all_employees\n\n"
                "## Overview\n\n"
                "AcmeCorp offers a 60-day refund window.\n\n"
                "## Eligibility\n\n"
                "- Purchase must be made directly.\n"
            )

        with open(v2_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v2.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v2_id = resp.json()["document_id"]

        v3_path = tempfile.mktemp(suffix=".md")
        with open(v3_path, "w") as f:
            f.write(
                "# Refund Policy v3\n\n"
                "Department: Finance\n"
                "Access Level: all_employees\n\n"
                "## Overview\n\n"
                "AcmeCorp offers a 90-day refund window.\n\n"
                "## Eligibility\n\n"
                "- Purchase must be made directly.\n"
                "- Original packaging required.\n"
            )

        with open(v3_path, "rb") as f:
            resp = client.post(
                "/ingest",
                data={"source_uri": source_uri},
                files={"file": ("refund_v3.md", f, "text/markdown")},
            )
        assert resp.status_code == 200
        v3_id = resp.json()["document_id"]

        try:
            resp = client.get(f"/documents/{v2_id}")
            assert resp.status_code == 200
            body = resp.json()
            chain = body["version_chain"]
            assert len(chain) == 3
            assert chain[0]["id"] == v1_id
            assert chain[0]["superseded_by"] == v2_id
            assert chain[1]["id"] == v2_id
            assert chain[1]["superseded_by"] == v3_id
            assert chain[2]["id"] == v3_id
            assert chain[2]["superseded_by"] is None

            with open(v2_path, "rb") as f:
                resp = client.post(
                    "/ingest",
                    data={"source_uri": source_uri},
                    files={"file": ("refund_v2.md", f, "text/markdown")},
                )
            assert resp.status_code == 200
            assert resp.json()["document_id"] == v2_id

            resp = client.get(f"/documents/{v2_id}")
            assert resp.status_code == 200
            body = resp.json()
            chain = body["version_chain"]
            assert chain[1]["superseded_by"] == v3_id
        finally:
            _cleanup_doc(v1_id)
            _cleanup_doc(v2_id)
            _cleanup_doc(v3_id)
            os.unlink(v2_path)
            os.unlink(v3_path)
