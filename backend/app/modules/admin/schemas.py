"""Pydantic schemas for admin settings, scheduled reports, analytics, and patient feedback."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SettingUpsertRequest(BaseModel):
    """Create or update a configurable hospital setting."""

    key: str = Field(min_length=2, max_length=80)
    category: str = Field(default="clinical", max_length=48)
    value_json: dict[str, Any] = Field(default_factory=dict)
    threshold_status: str = Field(default="REQUIRES CLINICAL SIGN-OFF", max_length=64)


class HospitalSettingRead(BaseModel):
    """Hospital setting DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    category: str
    value_json: dict[str, Any]
    threshold_status: str
    updated_at: datetime


class ScheduledReportCreate(BaseModel):
    """Schedule daily, weekly, or monthly analytics report delivery."""

    report_name: str = Field(min_length=2, max_length=120)
    dashboard: str = Field(
        pattern="^(patient_flow|doctors|beds|icu|lab_radiology|pharmacy|finance|staff|patient_experience|predictive)$"
    )
    frequency: str = Field(default="daily", pattern="^(daily|weekly|monthly)$")
    export_format: str = Field(default="pdf", pattern="^(pdf|excel)$")
    recipients: list[str] = Field(default_factory=list)


class ScheduledReportRead(BaseModel):
    """Scheduled report DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    report_name: str
    dashboard: str
    frequency: str
    export_format: str
    recipients: list[str]
    last_run_at: datetime | None
    is_active: bool
    created_at: datetime


class FeedbackCreate(BaseModel):
    """Patient feedback or complaint submission."""

    visit_id: uuid.UUID | None = None
    patient_id: uuid.UUID | None = None
    category: str = Field(default="feedback", pattern="^(feedback|complaint|suggestion)$")
    rating: int = Field(default=5, ge=1, le=5)
    department: str = Field(default="General", max_length=80)
    comment: str = Field(min_length=3, max_length=2000)


class FeedbackResolveRequest(BaseModel):
    """Admin resolution for complaint or feedback."""

    status: str = Field(default="resolved", pattern="^(in_review|resolved)$")
    resolution_notes: str = Field(min_length=2, max_length=500)


class FeedbackRead(BaseModel):
    """Patient feedback DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID | None
    category: str
    rating: int
    department: str
    comment: str
    status: str
    resolution_notes: str | None
    resolved_by: uuid.UUID | None
    resolved_at: datetime | None
    created_at: datetime


class QueueAgingConfig(BaseModel):
    """Queue aging and consultation wait-time estimation settings."""

    aging_step_minutes: int = Field(default=20, ge=1, le=240)
    max_boost: int = Field(default=2, ge=0, le=10)
    avg_consult_minutes: int = Field(default=12, ge=1, le=120)


class IcuTimingConfig(BaseModel):
    """ICU alarm escalation and stale-monitor timing settings."""

    escalation_seconds: int = Field(default=120, ge=1, le=3600)
    escalation_repeat_seconds: int = Field(default=120, ge=1, le=3600)
    monitor_stale_seconds: int = Field(default=180, ge=1, le=3600)
    fallback_after_escalations: int = Field(default=2, ge=1, le=20)


class CancellationPolicyConfig(BaseModel):
    """Appointment cancellation refund policy settings (REQUIRES HOSPITAL DECISION)."""

    refund_cutoff_hours: int = Field(default=24, ge=0, le=720)
    refund_percent_before_cutoff: int = Field(default=100, ge=0, le=100)
    refund_percent_after_cutoff: int = Field(default=50, ge=0, le=100)


class BedStayBillingPolicyConfig(BaseModel):
    """IPD/ICU bed-stay day counting rule (REQUIRES HOSPITAL DECISION)."""

    counting_mode: str = Field(default="24h_block", pattern="^(24h_block|calendar_day)$")
    grace_hours: int = Field(default=2, ge=0, le=12)


class OperationalLimitsRead(BaseModel):
    """Consolidated hospital operational and clinical-timing limits."""

    registration_validity_months: int
    slot_hold_minutes: int
    queue_aging_config: QueueAgingConfig
    icu_timing_config: IcuTimingConfig
    cancellation_policy: CancellationPolicyConfig = Field(default_factory=CancellationPolicyConfig)
    bed_stay_billing_policy: BedStayBillingPolicyConfig = Field(
        default_factory=BedStayBillingPolicyConfig
    )
    queue_aging_threshold_status: str = "REQUIRES CLINICAL SIGN-OFF"
    icu_timing_threshold_status: str = "REQUIRES CLINICAL SIGN-OFF"
    cancellation_policy_status: str = "REQUIRES HOSPITAL DECISION"
    bed_stay_billing_policy_status: str = "REQUIRES HOSPITAL DECISION"


class OperationalLimitsUpdate(BaseModel):
    """Update one or more hospital operational or clinical-timing limits."""

    registration_validity_months: int | None = Field(default=None, ge=1, le=120)
    slot_hold_minutes: int | None = Field(default=None, ge=1, le=240)
    queue_aging_config: QueueAgingConfig | None = None
    icu_timing_config: IcuTimingConfig | None = None
    cancellation_policy: CancellationPolicyConfig | None = None
    bed_stay_billing_policy: BedStayBillingPolicyConfig | None = None
    clinical_signed_off: bool = False
    threshold_status: str | None = Field(default=None, max_length=64)
