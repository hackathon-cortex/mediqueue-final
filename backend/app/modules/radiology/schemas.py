"""Pydantic schemas for radiology modalities, slots, orders, arrival checks, reports, and verification."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ModalityCreate(BaseModel):
    """Create or update an imaging modality."""

    code: str = Field(min_length=2, max_length=24)
    name: str = Field(min_length=2, max_length=120)
    room_name: str = Field(default="Imaging Suite 1", max_length=80)
    slot_duration_minutes: int = Field(default=30, ge=10, le=180)
    price: Decimal = Field(default=Decimal("1200.00"), ge=0)
    tax_percent: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)


class ModalityRead(BaseModel):
    """Imaging modality DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    room_name: str
    slot_duration_minutes: int
    price: Decimal
    tax_percent: Decimal
    is_active: bool


class ModalitySlotRead(BaseModel):
    """Availability slot for an imaging modality on a date."""

    modality_code: str
    slot_date: date
    slot_time: str
    status: str
    order_code: str | None = None


class RadiologyOrderCreate(BaseModel):
    """Doctor imaging order payload."""

    visit_id: uuid.UUID
    modality_code: str = Field(min_length=2, max_length=24)
    study_name: str = Field(min_length=2, max_length=200)
    priority: str = Field(default="routine", pattern="^(routine|urgent|STAT)$")
    clinical_notes: str | None = Field(default=None, max_length=500)


class RadiologyScheduleRequest(BaseModel):
    """Assign date and slot time to a radiology order."""

    scheduled_date: date
    slot_time: str = Field(pattern=r"^\d{2}:\d{2}$")


class ArrivalCheckRequest(BaseModel):
    """Mandatory imaging pre-scan safety checklist."""

    identity_verified: bool
    contrast_required: bool = False
    allergy_checked: bool
    has_contrast_allergy: bool = False
    pregnancy_screened: bool
    is_pregnant: bool = False
    notes: str | None = Field(default=None, max_length=300)


class RadiologyDraftRequest(BaseModel):
    """Technician/radiologist drafts report and runs AI quantitative measurements."""

    draft_text: str = Field(min_length=3)
    urgent_finding: bool = False
    urgent_notes: str | None = Field(default=None, max_length=500)


class RadiologyVerifyRequest(BaseModel):
    """Radiologist approves, edits & approves, or rejects a draft report."""

    action: str = Field(pattern="^(approve|edit_approve|reject)$")
    edited_report_text: str | None = None
    rejection_reason: str | None = Field(default=None, max_length=500)


class RadiologyReportRead(BaseModel):
    """Radiology report DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    radiology_order_id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    draft_text: str
    drafted_by: uuid.UUID | None
    drafted_at: datetime | None
    ai_measurements: dict[str, Any]
    ai_summary: str | None
    ai_model_version: str | None
    ai_generated_at: datetime | None
    urgent_finding: bool
    urgent_notes: str | None
    final_report_text: str | None
    verification_status: str
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    rejection_reason: str | None
    published_at: datetime | None
    published_by: uuid.UUID | None


class RadiologyOrderRead(BaseModel):
    """Radiology order DTO with nested report."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_code: str
    patient_id: uuid.UUID
    patient_code: str
    visit_id: uuid.UUID
    doctor_id: uuid.UUID
    modality_code: str
    study_name: str
    priority: str
    clinical_notes: str | None
    status: str
    scheduled_date: date | None
    slot_time: str | None
    accession_id: str | None
    arrival_checks: dict[str, Any]
    arrived_at: datetime | None
    scanned_at: datetime | None
    image_refs: list[dict[str, Any]]
    created_at: datetime
    report: RadiologyReportRead | None = None
