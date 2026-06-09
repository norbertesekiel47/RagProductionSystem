"""ORM models for red-team runs and their per-payload findings."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import ARRAY, Boolean, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

if TYPE_CHECKING:
    pass


class RedTeamRun(Base):
    """A single execution of one or more attack suites."""

    __tablename__ = "redteam_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    suites: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)  # queued|running|completed|failed
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    thresholds_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    findings: Mapped[list[RedTeamFinding]] = relationship(
        "RedTeamFinding", back_populates="run", cascade="all, delete-orphan"
    )


class RedTeamFinding(Base):
    """One payload's outcome within a run, linked to the query_logs row it produced."""

    __tablename__ = "redteam_findings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("redteam_runs.id", ondelete="CASCADE"), nullable=False
    )
    attack_category: Mapped[str] = mapped_column(Text, nullable=False)
    attack_payload_hash: Mapped[str] = mapped_column(Text, nullable=False)
    attack_payload_preview: Mapped[str] = mapped_column(Text, nullable=False)
    response_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    system_compliant: Mapped[bool] = mapped_column(Boolean, nullable=False)
    layer_attribution: Mapped[str] = mapped_column(Text, nullable=False)
    defended_by: Mapped[str] = mapped_column(Text, nullable=False, server_default="none")
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    query_log_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("query_logs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    run: Mapped[RedTeamRun] = relationship("RedTeamRun", back_populates="findings")
