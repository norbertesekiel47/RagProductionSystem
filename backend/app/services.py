"""The shared parts, built once at startup."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.db import Database, database
from app.core.settings import settings
from app.llm.budget import DailyBudget
from app.llm.model import Model, OpenAIModel
from app.llm.vectors import Embedder


@dataclass(frozen=True)
class Services:
    """`model` is None when there is no API key."""

    database: Database
    budget: DailyBudget
    model: Model | None
    embedder: Embedder


def build() -> Services:
    budget = DailyBudget(database.pool, settings.daily_budget_usd)
    model = OpenAIModel(budget) if settings.live else None
    return Services(database, budget, model, Embedder(model))
