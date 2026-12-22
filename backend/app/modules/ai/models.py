"""AI assessment ORM models storing inputs, model_version, outputs, and human decision."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class TriageAssessment(Base, BaseModelMixin):
    """Persisted AI triage suggestion and mandatory human confirm/override log."""

    __tablename__ = "triage_assessments"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_triage_assessments_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_triage_assessments_visit_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    inputs_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    suggested_urgency: Mapped[str] = mapped_column(String(24), nullable=False)
    suggested_specialty: Mapped[str] = mapped_column(String(120), nullable=False)
    suggested_doctors: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    matched_rules: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    human_decision: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    final_urgency: Mapped[str] = mapped_column(String(24), nullable=False)
    final_specialty: Mapped[str] = mapped_column(String(120), nullable=False)
    override_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    emergency_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
