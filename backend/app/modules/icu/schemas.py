"""Pydantic schemas for ICU readings, thresholds, alarms, nursing reports, handovers, and rounds."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class IcuThresholdUpdate(BaseModel):
    """Admin-configurable ICU alarm & escalation rules (REQUIRES CLINICAL SIGN-OFF)."""

    hr_min: int = Field(default=50, ge=20, le=100)
    hr_max: int = Field(default=120, ge=80, le=220)
    spo2_min: int = Field(default=90, ge=60, le=99)
    bp_sys_min: int = Field(default=90, ge=50, le=140)
    bp_sys_max: int = Field(default=180, ge=120, le=260)
    rr_min: int = Field(default=10, ge=4, le=20)
    rr_max: int = Field(default=28, ge=18, le=60)
    temp_max: Decimal = Field(default=Decimal("39.0"), ge=36, le=43)
    escalation_seconds: int = Field(default=120, ge=5, le=1800)
    monitor_stale_seconds: int = Field(default=180, ge=15, le=3600)
    escalation_repeat_seconds: int = Field(default=120, ge=5, le=1800)
    fallback_after_escalations: int = Field(default=2, ge=1, le=20)


class IcuThresholdRead(BaseModel):
    """ICU threshold config DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    hr_min: int
    hr_max: int
    spo2_min: int
    bp_sys_min: int
    bp_sys_max: int
    rr_min: int
    rr_max: int
    temp_max: Decimal
    escalation_seconds: int
    monitor_stale_seconds: int
    escalation_repeat_seconds: int
    fallback_after_escalations: int
    threshold_status: str


class IcuReadingCreate(BaseModel):
    """Record monitor or manual ICU vital signs for an occupied bed."""

    bed_id: uuid.UUID
    source: str = Field(default="monitor", pattern="^(monitor|manual)$")
    hr_bpm: int = Field(ge=20, le=250)
    bp_sys: int = Field(ge=40, le=280)
    bp_dia: int = Field(ge=20, le=180)
    spo2_pct: int = Field(ge=40, le=100)
    resp_rate: int = Field(default=16, ge=4, le=60)
    temp_c: Decimal = Field(default=Decimal("37.0"), ge=30, le=44)
    consciousness: str = Field(default="alert", pattern="^(alert|voice|pain|unresponsive)$")
    on_supplemental_o2: bool = False
    recorded_at: datetime | None = None


class IcuReadingRead(BaseModel):
    """ICU reading DTO including computed NEWS2 score."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bed_id: uuid.UUID
    bed_code: str
    admission_id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    monitor_id: str | None
    source: str
    hr_bpm: int
    bp_sys: int
    bp_dia: int
    spo2_pct: int
    resp_rate: int
    temp_c: Decimal
    consciousness: str
    on_supplemental_o2: bool
    news2_score: int
    news2_risk: str
    ews_model_version: str
    ews_breakdown: dict[str, int]
    recorded_at: datetime


class IcuAlarmRead(BaseModel):
    """ICU alarm DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bed_id: uuid.UUID
    bed_code: str
    patient_id: uuid.UUID
    patient_code: str
    visit_id: uuid.UUID
    admission_id: uuid.UUID
    alarm_type: str
    severity: str
    trigger_reason: str
    escalation_level: int
    escalation_repeat_count: int
    emergency_code: str | None
    status: str
    escalation_seconds: int
    triggered_at: datetime
    escalated_l1_at: datetime | None
    escalated_l2_at: datetime | None
    last_escalated_at: datetime | None
    fallback_dispatched_at: datetime | None
    acknowledged_by: uuid.UUID | None
    acknowledged_at: datetime | None
    acknowledgement_note: str | None


class AlarmAckRequest(BaseModel):
    """Nurse/doctor acknowledges an active ICU alarm."""

    note: str | None = Field(default=None, max_length=400)


class EmergencyCodeBroadcast(BaseModel):
    """Broadcast a hospital emergency code (CODE BLUE, CODE RED, etc.)."""

    bed_id: uuid.UUID
    code_name: str = Field(default="CODE BLUE", max_length=48)
    notes: str = Field(min_length=2, max_length=400)


class NursingReportCreate(BaseModel):
    """Create ICU nursing assessment and medication log."""

    bed_id: uuid.UUID
    shift: str = Field(default="morning", pattern="^(morning|evening|night)$")
    assessment_notes: str = Field(min_length=2)
    medication_log: list[dict[str, Any]] = Field(default_factory=list)


class NursingReportRead(BaseModel):
    """ICU nursing report DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bed_id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    shift: str
    assessment_notes: str
    medication_log: list[dict[str, Any]]
    logged_by: uuid.UUID
    logged_at: datetime


class HandoverCreate(BaseModel):
    """Create shift handover note for an occupied ICU bed."""

    bed_id: uuid.UUID
    to_nurse_id: uuid.UUID | None = None
    shift_from: str = Field(pattern="^(morning|evening|night)$")
    shift_to: str = Field(pattern="^(morning|evening|night)$")
    sbar_summary: str = Field(min_length=3)
    pending_tasks: list[str] = Field(default_factory=list)


class HandoverRead(BaseModel):
    """ICU shift handover DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bed_id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    from_nurse_id: uuid.UUID
    to_nurse_id: uuid.UUID | None
    shift_from: str
    shift_to: str
    sbar_summary: str
    pending_tasks: list[str]
    status: str
    acknowledged_by: uuid.UUID | None
    acknowledged_at: datetime | None
    created_at: datetime
