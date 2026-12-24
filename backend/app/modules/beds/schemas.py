"""Pydantic schemas for beds, admissions, transfers, discharge, tasks, and metrics."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BedCreate(BaseModel):
    """Create a hospital bed in the bed master."""

    bed_code: str = Field(min_length=2, max_length=32)
    ward_name: str = Field(min_length=2, max_length=64)
    bed_type: str = Field(
        pattern="^(general|semi_private|private|icu|hdu|isolation|emergency)$"
    )
    floor_number: int = Field(default=1, ge=0, le=30)
    equipment: list[str] = Field(default_factory=list)
    daily_charge: Decimal = Field(default=Decimal("1500.00"), ge=0)


class BedRead(BaseModel):
    """Bed DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bed_code: str
    ward_name: str
    bed_type: str
    floor_number: int
    equipment: list[str]
    daily_charge: Decimal
    status: str
    current_patient_id: uuid.UUID | None
    current_admission_id: uuid.UUID | None
    reserved_for_patient_id: uuid.UUID | None
    monitor_id: str | None


class BedStatusUpdateRequest(BaseModel):
    """Update bed status (cleaning -> available requires nurse/manager verification)."""

    status: str = Field(
        pattern="^(available|reserved|occupied|pending_discharge|cleaning|maintenance)$"
    )
    notes: str | None = Field(default=None, max_length=300)
    verify_cleaning: bool = False


class AdmissionCreate(BaseModel):
    """Create inpatient admission or place patient on bed waiting list."""

    visit_id: uuid.UUID
    requested_bed_type: str = Field(
        default="general",
        pattern="^(general|semi_private|private|icu|hdu|isolation|emergency)$",
    )
    required_equipment: list[str] = Field(default_factory=list)
    waiting_priority: str = Field(default="normal", pattern="^(normal|urgent|critical)$")
    diagnosis: str | None = Field(default=None, max_length=500)


class BedReserveRequest(BaseModel):
    """Reserve a specific bed for an admission."""

    admission_id: uuid.UUID


class BedCheckInRequest(BaseModel):
    """Check patient into a bed and bind bedside monitor ID."""

    admission_id: uuid.UUID
    monitor_id: str | None = Field(default=None, max_length=64)


class BedTransferRequest(BaseModel):
    """Transfer an admitted patient to a new bed with split charge calculation."""

    admission_id: uuid.UUID
    target_bed_id: uuid.UUID
    new_monitor_id: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=300)


class DischargeRequest(BaseModel):
    """Discharge inpatient, post remaining stay charges, and verify billing clearance."""

    discharge_summary: str = Field(min_length=3)
    follow_up_instructions: str | None = Field(default=None)
    skip_billing_clearance: bool = False


class AdmissionRead(BaseModel):
    """Admission DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    admission_code: str
    patient_id: uuid.UUID
    patient_code: str
    visit_id: uuid.UUID
    admitting_doctor_id: uuid.UUID
    requested_bed_type: str
    required_equipment: list[str]
    waiting_priority: str
    status: str
    bed_id: uuid.UUID | None
    monitor_id: str | None
    reserved_at: datetime | None
    checked_in_at: datetime | None
    discharged_at: datetime | None
    last_billed_date: date | None
    diagnosis: str | None
    discharge_summary: str | None
    follow_up_instructions: str | None
    transfer_history: list[dict[str, Any]]
    price_snapshot: dict[str, Any] | None = None
    admitted_price_date: date | None = None
    created_at: datetime


class TaskCreate(BaseModel):
    """Create housekeeping cleaning or porter transport task."""

    task_type: str = Field(pattern="^(cleaning|transport)$")
    bed_id: uuid.UUID | None = None
    admission_id: uuid.UUID | None = None
    patient_id: uuid.UUID | None = None
    priority: str = Field(default="normal", pattern="^(normal|urgent|stat)$")
    source_location: str | None = Field(default=None, max_length=120)
    destination_location: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=400)


class TaskStatusUpdate(BaseModel):
    """Update task lifecycle status (done / verified)."""

    status: str = Field(pattern="^(in_progress|done|verified)$")


class HospitalTaskRead(BaseModel):
    """Housekeeping / porter task DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_type: str
    bed_id: uuid.UUID | None
    admission_id: uuid.UUID | None
    patient_id: uuid.UUID | None
    priority: str
    status: str
    source_location: str | None
    destination_location: str | None
    notes: str | None
    completed_at: datetime | None
    verified_at: datetime | None
    created_at: datetime


class AdmissionBillingPreviewResponse(BaseModel):
    """Running IPD/ICU statement preview (not an invoice)."""

    admission_id: uuid.UUID
    admission_code: str
    visit_id: uuid.UUID
    status: str
    admitted_price_date: date | None
    counting_mode: str
    grace_hours: int
    policy_status: str = "REQUIRES HOSPITAL DECISION"
    bed_segments: list[dict[str, Any]] = Field(default_factory=list)
    total_bed_days: int = 0
    expected_bed_total: Decimal = Decimal("0.00")
    bill_status: str | None = None
    bill_net_total: Decimal = Decimal("0.00")
    paid_total: Decimal = Decimal("0.00")
    balance_due: Decimal = Decimal("0.00")


class BedMetricsResponse(BaseModel):
    """Hospital bed operations KPIs."""

    total_beds: int
    available_beds: int
    occupied_beds: int
    cleaning_beds: int
    occupancy_rate_pct: float
    average_los_days: float
    total_discharges: int
    avg_cleaning_turnaround_minutes: float
