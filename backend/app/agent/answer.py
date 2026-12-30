"""The shape of an answer: sentences, each with the quotes it rests on."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Status = Literal["verified", "unverified", "not_found", "stopped", "cut_off", "search_only"]

# The same words whether nothing covers the question or a page does that this person may not open.
NOT_FOUND = "I can't find this in the documents you can open."
STOPPED = "I ran out of time before I could answer this."
CUT_OFF = "This run ended before it had an answer."
SEARCH_ONLY = "No answer was written. There was only a search of the documents you can open."


@dataclass(frozen=True)
class Citation:
    """A quote and where it sits. `start` and `end` index into the passage body."""

    chunk_id: str
    quote: str
    document_id: str = ""
    title: str = ""
    heading: str = ""
    effective_from: str = ""
    current: bool = True
    start: int = -1
    end: int = -1


@dataclass(frozen=True)
class Sentence:
    text: str
    citations: tuple[Citation, ...] = ()
    calculation: str | None = None
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class Answer:
    status: Status
    sentences: tuple[Sentence, ...] = ()
    notes: tuple[str, ...] = field(default=())

    @property
    def text(self) -> str:
        if self.status == "not_found":
            return NOT_FOUND
        if self.status == "stopped":
            return STOPPED
        if self.status == "cut_off":
            return CUT_OFF
        if self.status == "search_only":
            return SEARCH_ONLY
        return " ".join(sentence.text.strip() for sentence in self.sentences)

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "text": self.text}


ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", "sentences"],
    "properties": {
        "found": {
            "type": "boolean",
            "description": "false when the passages do not answer the question. Then leave sentences empty.",
        },
        "sentences": {
            "type": "array",
            "description": "The answer, one to four short sentences, in reading order.",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "citations", "calculation"],
                "properties": {
                    "text": {"type": "string"},
                    "citations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["passage_id", "quote"],
                            "properties": {
                                "passage_id": {"type": "string"},
                                "quote": {
                                    "type": "string",
                                    "description": "The words in that passage that prove the sentence, copied exactly.",
                                },
                            },
                        },
                    },
                    "calculation": {
                        "type": ["string", "null"],
                        "description": "The arithmetic behind a number you worked out, such as 90 * 3, and not its "
                        "result. Otherwise null.",
                    },
                },
            },
        },
    },
}


def draft_from(arguments: dict[str, Any]) -> tuple[bool, tuple[Sentence, ...]]:
    """Read the model's reply into (found, sentences). The schema is strict, so the keys are there."""
    sentences = tuple(
        Sentence(
            text=str(item["text"]).strip(),
            citations=tuple(Citation(str(c["passage_id"]).strip(), str(c["quote"])) for c in item["citations"]),
            calculation=item["calculation"] or None,
        )
        for item in arguments["sentences"]
        if str(item["text"]).strip()
    )
    return bool(arguments["found"]) and bool(sentences), sentences
