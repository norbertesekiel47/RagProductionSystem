"""Steps of a run. One `async with step(...)` gives the live stream, the stored trace and an
OpenTelemetry span from the same place, so the three cannot disagree."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from opentelemetry import trace

from app.llm.prices import Usage
from app.retrieval.search import Hit

tracer = trace.get_tracer("handbook")
Writer = Callable[[Any], None]


@dataclass
class Event:
    """`phase` is "start" or "end". Hits are for the live screen; the stored trace keeps only their ids."""

    phase: str
    kind: str
    name: str
    input: dict[str, Any]
    at: float
    output: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0
    usage: Usage = field(default_factory=Usage)
    hits: list[Hit] = field(default_factory=list)
    error: str | None = None


@asynccontextmanager
async def step(write: Writer, kind: str, name: str, given: dict[str, Any]) -> AsyncIterator[Event]:
    started = time.monotonic()
    write(Event("start", kind, name, given, started))
    record = Event("end", kind, name, given, started)
    # A provider's error message can repeat the question, so a span gets only the kind of error.
    with tracer.start_as_current_span(f"{kind} {name}", record_exception=False, set_status_on_exception=False) as span:
        try:
            yield record
        except Exception as error:
            record.error = type(error).__name__
            span.set_status(trace.StatusCode.ERROR, record.error)
            raise
        finally:
            record.duration_ms = round((time.monotonic() - started) * 1000)
            # Ids, counts and cost only. Document text and questions stay out of the telemetry.
            span.set_attribute("gen_ai.operation.name", "execute_tool" if kind == "tool" else "chat")
            span.set_attribute("gen_ai.usage.input_tokens", record.usage.input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", record.usage.output_tokens)
            span.set_attribute("handbook.cost_usd", float(record.usage.cost_usd))
            span.set_attribute("handbook.chunk_ids", [hit.chunk_id for hit in record.hits])
            write(record)
