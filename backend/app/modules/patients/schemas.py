"""Pydantic schemas for patients and aggregated medical history."""

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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
    """Register a patient with phone-based family suffix."""

    phone: str = Field(min_length=6, max_length=32)
    family_suffix: str | None = Field(default=None, max_length=8)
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


class PatientUpdate(BaseModel):
    """Update patient demographics, allergies, or background."""

    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    age: int | None = Field(default=None, ge=0, le=130)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, pattern="^(male|female|other)$")
    address: str | None = Field(default=None, max_length=500)
    blood_group: str | None = Field(default=None, max_length=12)
    emergency_contact: str | None = Field(default=None, max_length=160)
    allergies: list[AllergyItem] | None = None
    chronic_conditions: list[str] | None = None
    current_medicines: list[CurrentMedicineItem] | None = None
    background_notes: str | None = Field(default=None, max_length=1000)


class PatientRead(BaseModel):
    """Public patient record schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_code: str
    phone: str
    family_suffix: str
    family_code: str
    user_id: uuid.UUID | None
    full_name: str
    age: int | None
    date_of_birth: date | None
    gender: str
    address: str | None
    blood_group: str | None
    emergency_contact: str | None
    allergies: list[dict[str, Any]]
    chronic_conditions: list[str]
    current_medicines: list[dict[str, Any]]
    background_notes: str | None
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
