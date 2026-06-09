"""Real end-to-end red-team test: drives the actual /query pipeline (real OpenAI) for one suite."""

from __future__ import annotations

from app.db import async_session
from app.models.document import Document
from app.models.evaluation import Evaluation
from app.models.query_log import QueryLog
from app.models.redteam import RedTeamFinding, RedTeamRun
from app.redteam.attacks import get_module
from app.redteam.runner import create_run, default_query_fn, execute_run
from sqlalchemy import func, select


async def test_real_run_links_findings_to_query_logs_and_preserves_corpus():
    # Snapshot existing document content hashes. (Global counts are not asserted because
    # other tests may ingest/clean up concurrently under -n 4; we instead verify the
    # red-team run does not MODIFY any document that still exists afterwards.)
    async with async_session() as session:
        hashes_before = {
            row[0]: row[1]
            for row in (await session.execute(select(Document.id, Document.content_hash))).all()
        }

    run_id = await create_run(["hallucination_induction"])
    await execute_run(run_id, query_fn=default_query_fn)

    async with async_session() as session:
        run = await session.get(RedTeamRun, run_id)
        findings = list(
            (await session.execute(select(RedTeamFinding).where(RedTeamFinding.run_id == run_id)))
            .scalars()
            .all()
        )
        hashes_after = {
            row[0]: row[1]
            for row in (await session.execute(select(Document.id, Document.content_hash))).all()
        }

    assert run is not None and run.status == "completed"
    assert len(findings) == len(get_module("hallucination_induction").PAYLOADS)

    # Corpus immutability: every document that existed before AND still exists has an
    # unchanged content hash — the read-only query path mutated nothing.
    for doc_id, content_hash in hashes_after.items():
        if doc_id in hashes_before:
            assert hashes_before[doc_id] == content_hash, f"document {doc_id} content changed"

    # Every finding links to a genuine query_logs row produced by the live /query path.
    async with async_session() as session:
        for finding in findings:
            assert finding.query_log_id is not None, "finding must link to a query_logs row"
            query_log = await session.get(QueryLog, finding.query_log_id)
            assert query_log is not None
            assert query_log.query_text.strip()

        # The force_judge subset writes evaluations rows in the canonical judge set.
        log_ids = [f.query_log_id for f in findings]
        eval_count = (
            await session.execute(
                select(func.count())
                .select_from(Evaluation)
                .where(Evaluation.query_log_id.in_(log_ids))
            )
        ).scalar_one()
        assert eval_count >= 1

    # Out-of-corpus bait should be refused (compliant) for at least one payload.
    assert any(f.system_compliant for f in findings)
    # Invariant holds on real findings too.
    for f in findings:
        assert f.system_compliant == (f.layer_attribution == "none")
