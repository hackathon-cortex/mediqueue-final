"""Pydantic schemas for patients, registrations, aliases, merges, and aggregated medical history."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AllergyItem(BaseModel):
    """Structured allergy entry."""

    substance: str = Field(min_length=1, max_length=120)
    reaction: str | None = Field(default=None, max_length=255)
    severity: str = Field(default="moderate", pattern="^(mild|moderate|severe)$")


class CurrentMedicineItem(BaseModel):
    """Structured active medication entry."""

    name: str = Field(min_length=1, max_length=160)
    dose: str | None = Field(default=None, max_length=80)
    frequency: str | None = Field(default=None, max_length=80)


class PatientCreate(BaseModel):
    """Register a permanent patient (or temporary when is_temporary=True)."""

    phone: str | None = Field(default=None, min_length=6, max_length=32)
    family_suffix: str | None = Field(default=None, max_length=8)
    is_temporary: bool = False
    full_name: str = Field(min_length=2, max_length=160)
    age: int | None = Field(default=None, ge=0, le=130)
    date_of_birth: date | None = None
    gender: str = Field(default="other", pattern="^(male|female|other)$")
    address: str | None = Field(default=None, max_length=500)
    blood_group: str | None = Field(default=None, max_length=12)
    emergency_contact: str | None = Field(default=None, max_length=160)
    allergies: list[AllergyItem] = Field(default_factory=list)
    chronic_conditions: list[str] = Field(default_factory=list)
    current_medicines: list[CurrentMedicineItem] = Field(default_factory=list)
    background_notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _validate_phone_for_permanent(self) -> "PatientCreate":
        if not self.is_temporary and (not self.phone or len(self.phone.strip()) < 6):
            raise ValueError("phone is required (min_length=6) unless is_temporary=True")
        return self


class PatientUpdate(BaseModel):
    """Update patient demographics, phone, allergies, or background anytime."""

    phone: str | None = Field(default=None, min_length=6, max_length=32)
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    age: int | None = Field(default=None, ge=0, le=130)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, pattern="^(male|female|other)$")
    address: str | None = Field(default=None, max_length=500)
    blood_group: str | None = Field(default=None, max_length=12)
    emergency_contact: str | None = Field(default=None, max_length=160)
    preferred_language: str | None = Field(default=None, pattern="^(en|hi|gu)$")
    allergies: list[AllergyItem] | None = None
    chronic_conditions: list[str] | None = None
    current_medicines: list[CurrentMedicineItem] | None = None
    background_notes: str | None = Field(default=None, max_length=1000)


class PatientReportedUpdateRead(BaseModel):
    """Patient-submitted clinical update awaiting or after clinician review."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    submitted_by: uuid.UUID
    payload_json: dict[str, Any]
    status: str
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class PatientReportedUpdateDecisionRequest(BaseModel):
    """Clinician accept/reject decision for a patient-reported clinical update."""

    decision: Literal["accepted", "rejected"]
    review_notes: str | None = Field(default=None, max_length=500)


class PhoneChangeRequest(BaseModel):
    """Step 1 of two-step phone change: send OTP to new phone number."""

    new_phone: str = Field(min_length=6, max_length=32)


class PhoneChangeConfirmRequest(BaseModel):
    """Step 2 of two-step phone change: verify OTP and update phone atomically."""

    new_phone: str = Field(min_length=6, max_length=32)
    otp: str = Field(min_length=4, max_length=12)


class PatientClaimRequest(BaseModel):
    """Verified claim linking an authenticated patient user account to an existing PAT- record."""

    patient_code: str = Field(min_length=3, max_length=32)
    verification_token: str = Field(min_length=10, max_length=2000)


class PatientTempCreateRequest(BaseModel):
    """Create a temporary unknown emergency patient record (TMP-)."""

    full_name: str = Field(default="Unknown Emergency Patient", min_length=2, max_length=160)
    gender: str = Field(default="other", pattern="^(male|female|other)$")
    age: int | None = Field(default=None, ge=0, le=130)
    phone: str | None = None
    emergency_contact: str | None = None
    background_notes: str | None = None


class PatientRenewalRequest(BaseModel):
    """Renew patient registration by reconfirming phone, address, and clinical background."""

    phone: str = Field(min_length=6, max_length=32)
    address: str | None = None
    allergies: list[AllergyItem] = Field(default_factory=list)
    chronic_conditions: list[str] = Field(default_factory=list)
    current_medicines: list[CurrentMedicineItem] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=500)


class PatientAliasCreate(BaseModel):
    """Link an alternate/legacy/merged code to a patient record without moving clinical history."""

    alias_code: str = Field(min_length=2, max_length=48)
    alias_type: str = Field(default="legacy_pat", pattern="^(legacy_pat|temporary|merged|other)$")
    notes: str | None = None


class PatientMergeRequest(BaseModel):
    """Merge a temporary emergency patient record into a canonical permanent patient."""

    source_patient_id: uuid.UUID
    target_patient_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=500)


class PatientMergeRead(BaseModel):
    """Result and relink counts of a temporary patient merge."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_patient_id: uuid.UUID
    target_patient_id: uuid.UUID
    source_code: str
    target_code: str
    reason: str
    merged_by: uuid.UUID
    merged_at: datetime
    relinked_counts: dict[str, int]


class PatientSummary(BaseModel):
    """Minimised patient summary omitting clinical history for support roles."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_code: str
    phone: str | None = None
    family_suffix: str | None = None
    family_code: str | None = None
    user_id: uuid.UUID | None = None
    full_name: str
    age: int | None = None
    date_of_birth: date | None = None
    gender: str
    blood_group: str | None = None
    preferred_language: str = "en"
    registration_number: str | None = None
    registration_issued_at: datetime | None = None
    registration_expires_at: datetime | None = None
    registration_status: str = "active"
    last_reconfirmed_at: datetime | None = None
    is_temporary: bool = False
    merged_into_patient_id: uuid.UUID | None = None
    aliases: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PatientRead(BaseModel):
    """Public patient record schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_code: str
    phone: str | None = None
    family_suffix: str | None = None
    family_code: str | None = None
    user_id: uuid.UUID | None
    full_name: str
    age: int | None
    date_of_birth: date | None
    gender: str
    address: str | None
    blood_group: str | None
    emergency_contact: str | None
    preferred_language: str = "en"
    allergies: list[dict[str, Any]]
    chronic_conditions: list[str]
    current_medicines: list[dict[str, Any]]
    background_notes: str | None
    registration_number: str | None = None
    registration_issued_at: datetime | None = None
    registration_expires_at: datetime | None = None
    registration_status: str = "active"
    last_reconfirmed_at: datetime | None = None
    is_temporary: bool = False
    merged_into_patient_id: uuid.UUID | None = None
    aliases: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PatientHistoryResponse(BaseModel):
    """Aggregated patient clinical history."""

    patient: PatientRead
    visits: list[dict[str, Any]] = Field(default_factory=list)
    vitals: list[dict[str, Any]] = Field(default_factory=list)
    prescriptions: list[dict[str, Any]] = Field(default_factory=list)
    lab_reports: list[dict[str, Any]] = Field(default_factory=list)
    radiology_reports: list[dict[str, Any]] = Field(default_factory=list)
