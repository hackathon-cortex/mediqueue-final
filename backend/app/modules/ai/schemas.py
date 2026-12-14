"""Pydantic schemas for AI triage assessment and human confirm/override."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TriageVitalsInput(BaseModel):
    """Optional vitals passed to AI triage."""

    bp_systolic: int | None = None
    pulse_bpm: int | None = None
    spo2_pct: int | None = None
    temperature_c: float | None = None


class TriageRequest(BaseModel):
    """Input payload for POST /ai/triage."""

    patient_id: uuid.UUID
    visit_id: uuid.UUID | None = None
    symptoms: list[str] = Field(default_factory=list)
    free_text: str | None = Field(default=None, max_length=1000)
    age: int | None = Field(default=None, ge=0, le=130)
    vitals: TriageVitalsInput | None = None


class TriageOverrideRequest(BaseModel):
    """Human confirmation or override on an AI triage suggestion."""

    action: str = Field(pattern="^(confirm|override)$")
    final_urgency: str | None = Field(default=None, pattern="^(routine|urgent|critical)$")
    final_specialty: str | None = Field(default=None, max_length=120)
    reason: str | None = Field(default=None, max_length=500)
    trigger_emergency: bool = False
    doctor_id: uuid.UUID | None = None


class TriageAssessmentRead(BaseModel):
    """Stored AI triage assessment with human decision status."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID | None
    inputs_json: dict[str, Any]
    model_version: str
    suggested_urgency: str
    suggested_specialty: str
    suggested_doctors: list[dict[str, Any]]
    matched_rules: list[str]
    human_decision: str
    final_urgency: str
    final_specialty: str
    override_reason: str | None
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    emergency_triggered: bool
    created_at: datetime
