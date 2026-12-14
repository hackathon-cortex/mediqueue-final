"""Pydantic schemas for vitals, consultations, and visit summaries."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class VitalCreate(BaseModel):
    """Nurse vital signs entry."""

    bp_systolic: int = Field(ge=40, le=300)
    bp_diastolic: int = Field(ge=20, le=200)
    pulse_bpm: int = Field(ge=20, le=250)
    temperature_c: Decimal = Field(ge=Decimal("30.0"), le=Decimal("45.0"))
    spo2_pct: int = Field(ge=40, le=100)
    weight_kg: Decimal | None = Field(default=None, gt=0, le=400)
    notes: str | None = Field(default=None, max_length=500)


class VitalRead(BaseModel):
    """Recorded vitals with critical range flags."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    bp_systolic: int
    bp_diastolic: int
    pulse_bpm: int
    temperature_c: Decimal
    spo2_pct: int
    weight_kg: Decimal | None
    notes: str | None
    recorded_by: uuid.UUID
    recorded_at: datetime
    is_critical: bool
    critical_flags: list[str]
    threshold_status: str


class ConsultationOrderBundle(BaseModel):
    """Multiple orders placed during a single consultation."""

    prescription_notes: list[str] = Field(default_factory=list)
    lab_tests: list[str] = Field(default_factory=list)
    radiology_studies: list[str] = Field(default_factory=list)
    admission_requested: bool = False
    admission_bed_type: str | None = None
    discharge_advice: str | None = None


class ConsultationCreate(BaseModel):
    """Doctor consultation submission."""

    visit_id: uuid.UUID
    diagnosis: str = Field(min_length=2, max_length=500)
    clinical_notes: str | None = Field(default=None, max_length=2000)
    orders: ConsultationOrderBundle = Field(default_factory=ConsultationOrderBundle)
    follow_up_date: date | None = None
    disposition: str = Field(default="completed", pattern="^(completed|admit|follow_up|discharge)$")


class ConsultationRead(BaseModel):
    """Saved doctor consultation schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    doctor_id: uuid.UUID
    diagnosis: str
    clinical_notes: str | None
    orders_summary: dict[str, Any]
    follow_up_date: date | None
    disposition: str
    created_at: datetime


class VisitSummaryResponse(BaseModel):
    """Complete clinical summary for a visit."""

    visit: dict[str, Any]
    patient: dict[str, Any]
    vitals: list[VitalRead]
    consultations: list[ConsultationRead]
    bill: dict[str, Any] | None = None


class ReportReviewRead(BaseModel):
    """Section 9 doctor review queue item."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    report_id: uuid.UUID
    report_type: str
    order_code: str
    doctor_id: uuid.UUID
    original_doctor_id: uuid.UUID
    routing_outcome: str
    is_critical: bool
    critical_flags: list[str]
    follow_up_visit_id: uuid.UUID | None
    follow_up_date: date | None
    status: str
    review_notes: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class ReportReviewActionRequest(BaseModel):
    """Doctor marks a published report as reviewed."""

    review_notes: str | None = Field(default=None, max_length=500)


class ReportTrendResponse(BaseModel):
    """Chronological lab and radiology trend comparison for a patient."""

    patient_id: uuid.UUID
    lab_series: list[dict[str, Any]]
    radiology_series: list[dict[str, Any]]
    numeric_deltas: dict[str, dict[str, Any]]
