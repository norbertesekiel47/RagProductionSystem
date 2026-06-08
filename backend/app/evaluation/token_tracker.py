"""Token usage tracking for per-stage cost accounting."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StageUsage:
    """Per-stage token usage counters."""

    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class TokenUsage:
    """Aggregated token usage across pipeline stages."""

    embedding: StageUsage = field(default_factory=StageUsage)
    planner: StageUsage = field(default_factory=StageUsage)
    generator: StageUsage = field(default_factory=StageUsage)
    validator: StageUsage = field(default_factory=StageUsage)

    @property
    def total_input(self) -> int:
        """Sum of input tokens across all stages."""
        return (
            self.embedding.input_tokens
            + self.planner.input_tokens
            + self.generator.input_tokens
            + self.validator.input_tokens
        )

    @property
    def total_output(self) -> int:
        """Sum of output tokens across all stages."""
        return (
            self.embedding.output_tokens
            + self.planner.output_tokens
            + self.generator.output_tokens
            + self.validator.output_tokens
        )

    def add(self, stage: str, input_tokens: int, output_tokens: int) -> None:
        """Add token counts to a named stage."""
        stage_obj = getattr(self, stage)
        stage_obj.input_tokens += input_tokens
        stage_obj.output_tokens += output_tokens

    def to_json(self) -> dict[str, Any]:
        """Serialize usage as a dict with per-stage breakdowns."""
        return {
            "input_tokens": self.total_input,
            "output_tokens": self.total_output,
            "embedding": {
                "input_tokens": self.embedding.input_tokens,
                "output_tokens": self.embedding.output_tokens,
            },
            "planner": {
                "input_tokens": self.planner.input_tokens,
                "output_tokens": self.planner.output_tokens,
            },
            "generator": {
                "input_tokens": self.generator.input_tokens,
                "output_tokens": self.generator.output_tokens,
            },
            "validator": {
                "input_tokens": self.validator.input_tokens,
                "output_tokens": self.validator.output_tokens,
            },
        }

    def compute_cost(self) -> float:
        """Compute cost in USD for gpt-4o-mini token-rate formula."""
        # gpt-4o-mini: $0.15 per 1M input tokens, $0.60 per 1M output tokens
        return (self.total_input * 0.15 / 1_000_000) + (self.total_output * 0.60 / 1_000_000)
