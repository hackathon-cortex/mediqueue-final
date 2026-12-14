"""Patient ORM model."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import JSON, Date, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class Patient(Base, BaseModelMixin):
    """Registered patient with phone-based family suffix and medical background."""

    __tablename__ = "patients"

    patient_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    family_suffix: Mapped[str] = mapped_column(String(8), nullable=False, default="01")
    family_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)

    full_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str] = mapped_column(String(24), nullable=False, default="other")
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    blood_group: Mapped[str | None] = mapped_column(String(12), nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)

    allergies: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    chronic_conditions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    current_medicines: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    background_notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
