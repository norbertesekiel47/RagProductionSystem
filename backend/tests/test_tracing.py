"""One run, seen three ways that must agree: the live stream, the saved trace and the OpenTelemetry spans."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.llm.model import ModelError, Reply
from app.llm.prices import PRICES, usage
from app.runs.store import Recorder, delete_old_runs
from tests.fakes import Request, ScriptedModel, cites, searches
from tests.world import PEOPLE, World, ask

QUESTION = "How long may I be away on holiday?"
QUOTE = "25 days of paid annual leave"
STEPS = ["model decide", "tool search", "model decide", "tool search", "model decide", "check verify"]


@pytest.fixture(scope="session")
def exporter() -> InMemorySpanExporter:
    """The provider can be set only once in a process."""
    exporter, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return exporter


@pytest.fixture
def spans(exporter: InMemorySpanExporter) -> Iterator[InMemorySpanExporter]:
    exporter.clear()
    yield exporter


def model() -> ScriptedModel:
    return ScriptedModel(searches("front desk visitors"), searches("annual leave"), cites("You get 25 days.", QUOTE))


def steps_in(spans: InMemorySpanExporter) -> list[ReadableSpan]:
    """The spans this project makes. FastAPI adds a few of its own."""
    return [
        s for s in spans.get_finished_spans() if s.instrumentation_scope and s.instrumentation_scope.name == "handbook"
    ]


def carried(span: ReadableSpan) -> str:
    """Everything a span would send to a collector, apart from its name and times."""
    events = [[event.name, dict(event.attributes or {})] for event in span.events]
    return json.dumps([dict(span.attributes or {}), events, span.status.description], default=str)


async def test_a_run_gives_one_span_per_step_with_tokens_and_cost(small: World, spans: InMemorySpanExporter) -> None:
    async with small.client("new_hire", model()) as client:
        await ask(client, QUESTION)
    finished = steps_in(spans)
    assert [span.name for span in finished] == STEPS
    decide = dict(finished[0].attributes or {})
    assert decide["gen_ai.operation.name"] == "chat"
    assert (decide["gen_ai.usage.input_tokens"], decide["gen_ai.usage.output_tokens"]) == (100, 20)
    assert decide["handbook.cost_usd"] == pytest.approx(0.0001)
    search = dict(finished[3].attributes or {})
    assert search["gen_ai.operation.name"] == "execute_tool"
    assert search["handbook.chunk_ids"]


async def test_spans_carry_no_page_text_and_no_question(small: World, spans: InMemorySpanExporter) -> None:
    async with small.client("new_hire", model()) as client:
        await ask(client, QUESTION)
    sent = " ".join(carried(span) for span in spans.get_finished_spans())
    for private in (QUESTION, QUOTE, "front desk", "You get 25 days", "annual leave"):
        assert private not in sent


async def test_a_failed_step_is_marked_as_failed_without_what_the_error_said(
    small: World, spans: InMemorySpanExporter
) -> None:
    """Providers sometimes repeat the input in an error message."""

    def fails(request: Request) -> Reply:
        try:
            raise ValueError(f"400: cannot process {request.items}")
        except ValueError as error:
            raise ModelError("BadRequestError from the model provider") from error

    async with small.client("new_hire", ScriptedModel(fails)) as client:
        assert (await ask(client, QUESTION))[-1][0] == "error"
    (span,) = steps_in(spans)
    assert (span.name, span.status.is_ok) == ("model decide", False)
    assert "ModelError" in carried(span)
    assert QUESTION not in carried(span)


async def test_the_saved_steps_match_what_was_streamed(small: World) -> None:
    async with small.client("new_hire", model()) as client:
        events = await ask(client, QUESTION)
        answer = events[-1][1]
        saved = (await client.get(f"/api/runs/{answer['run_id']}")).json()
        (listed,) = (await client.get("/api/runs")).json()["runs"]
    streamed = [data for name, data in events if name == "step_done"]
    assert [f"{step['kind']} {step['name']}" for step in saved["steps"]] == STEPS
    assert [(s["name"], s["input"], s["duration_ms"], s["cost_usd"]) for s in saved["steps"]] == [
        (s["name"], s["input"], s["duration_ms"], s["cost_usd"]) for s in streamed
    ]
    assert saved["answer"]["sentences"] == answer["sentences"]
    # Three decisions and one check, 100 tokens in and 20 out each.
    assert (saved["input_tokens"], saved["output_tokens"]) == (400, 80)
    assert saved["cost_usd"] == pytest.approx(0.0004)
    assert (listed["id"], listed["steps"], listed["tokens"]) == (answer["run_id"], 6, 480)
    assert (listed["status"], listed["asked_by"]) == ("verified", "Noor")
    read = {hit["chunk_id"] for step in streamed for hit in step["hits"]}
    assert set(saved["passages"]) == read
    assert any(QUOTE in passage["body"] for passage in saved["passages"].values())


async def test_steps_are_stored_without_page_text(small: World) -> None:
    async with small.client("new_hire", model()) as client:
        await ask(client, QUESTION)
    stored = json.dumps(small.sql("SELECT input, output FROM run_steps"))
    assert "chunk_id" in stored
    assert QUOTE not in stored


async def test_old_runs_are_deleted_with_their_steps(small: World) -> None:
    async with small.client("new_hire", model()) as client:
        await ask(client, QUESTION)
    later = datetime.now(UTC) + timedelta(days=30)
    async with small.workers.connection() as connection:
        assert await delete_old_runs(connection, 31, later) == 0
        assert await delete_old_runs(connection, 29, later) == 1
    assert small.sql("SELECT count(*) FROM run_steps") == [(0,)]


def test_the_price_of_a_call_by_hand() -> None:
    # A million tokens in, half of them cached, and 200,000 out: 0.05 + 0.005 + 0.10 dollars.
    assert usage("gpt-6-luna", 1_000_000, 500_000, 200_000).cost_usd == Decimal("0.155")
    assert usage("gpt-6-luna", 0, 0, 0).cost_usd == 0


def test_a_model_without_a_price_is_an_error_and_never_free() -> None:
    assert "gpt-unknown" not in PRICES
    with pytest.raises(KeyError):
        usage("gpt-unknown", 1, 0, 1)


def test_run_ids_are_random() -> None:
    assert Recorder(PEOPLE["new_hire"], "q", "agent", "m").id.version == 4
