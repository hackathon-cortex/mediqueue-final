"""TriageEngine interface and rule-based multilingual (en, hi, gu) implementation."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class TriageOutput:
    """Output returned by a TriageEngine implementation."""

    urgency: str
    specialty: str
    matched_rules: list[str]
    model_version: str
    emergency_recommended: bool


class TriageEngine(ABC):
    """Abstract interface for AI symptom triage."""

    model_version: str = "base"

    @abstractmethod
    async def assess(
        self,
        *,
        symptoms: list[str],
        free_text: str | None,
        age: int | None,
        bp_systolic: int | None = None,
        pulse_bpm: int | None = None,
        spo2_pct: int | None = None,
        temperature_c: float | None = None,
    ) -> TriageOutput:
        """Suggest urgency level and specialty from symptoms, age, and vitals."""


CRITICAL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Cardiology": (
        "chest pain",
        "chest_pain",
        "angina",
        "सीने में दर्द",
        "छाती में दर्द",
        "છાતીમાં દુખાવો",
        "છાતીનો દુખાવો",
    ),
    "Emergency Medicine": (
        "unconscious",
        "stroke",
        "seizure",
        "severe bleeding",
        "breathlessness",
        "difficulty breathing",
        "बेहोश",
        "दौरा",
        "सांस फूलना",
        "सांस नहीं",
        "બેભાન",
        "શ્વાસ ચડવો",
        "શ્વાસ લેવામાં તકલીફ",
    ),
}

URGENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Orthopedics": (
        "fracture",
        "injury",
        "trauma",
        "bone pain",
        "चोट",
        "हड्डी",
        "ઈજા",
        "ફ્રેક્ચર",
    ),
    "Internal Medicine": (
        "high fever",
        "abdominal_pain",
        "abdominal pain",
        "dizziness",
        "vomiting",
        "तेज बुखार",
        "पेट दर्द",
        "चक्कर",
        "વધુ તાવ",
        "તાવ",
        "પેટમાં દુખાવો",
        "ચક્કર",
    ),
}

ROUTINE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "General Medicine": ("fever", "cough", "headache", "बुखार", "खांसी", "सिर दर्द", "તાવ", "ઉધરસ", "માથાનો દુખાવો"),
}


class RuleBasedTriageEngine(TriageEngine):
    """Rule-based multilingual triage engine (en, hi, gu). Decision support only."""

    model_version = "triage-rule-v1"

    async def assess(
        self,
        *,
        symptoms: list[str],
        free_text: str | None,
        age: int | None,
        bp_systolic: int | None = None,
        pulse_bpm: int | None = None,
        spo2_pct: int | None = None,
        temperature_c: float | None = None,
    ) -> TriageOutput:
        haystack = " ".join([*symptoms, free_text or ""]).lower()
        matched: list[str] = []
        urgency = "routine"
        specialty = "Internal Medicine"

        # 1. Vitals red flags (REQUIRES CLINICAL SIGN-OFF)
        if spo2_pct is not None and spo2_pct < 92:
            matched.append(f"low_spo2:{spo2_pct}")
            urgency = "critical"
            specialty = "Emergency Medicine"
        if bp_systolic is not None and (bp_systolic >= 180 or bp_systolic < 90):
            matched.append(f"critical_bp:{bp_systolic}")
            urgency = "critical"
        if pulse_bpm is not None and (pulse_bpm >= 130 or pulse_bpm < 45):
            matched.append(f"critical_pulse:{pulse_bpm}")
            urgency = "critical"
        if temperature_c is not None and temperature_c >= 39.5:
            matched.append(f"high_temp:{temperature_c}")
            if urgency != "critical":
                urgency = "urgent"

        # 2. Red-flag symptom keywords (en / hi / gu)
        for spec, keywords in CRITICAL_KEYWORDS.items():
            for kw in keywords:
                if kw.lower() in haystack:
                    matched.append(f"critical_kw:{kw}")
                    urgency = "critical"
                    specialty = spec
                    break

        if urgency != "critical":
            for spec, keywords in URGENT_KEYWORDS.items():
                for kw in keywords:
                    if kw.lower() in haystack:
                        matched.append(f"urgent_kw:{kw}")
                        urgency = "urgent"
                        specialty = spec
                        break

        if urgency == "routine":
            for spec, keywords in ROUTINE_KEYWORDS.items():
                for kw in keywords:
                    if kw.lower() in haystack:
                        matched.append(f"routine_kw:{kw}")
                        specialty = spec
                        break

        # 3. Age modifiers
        if age is not None:
            if age <= 5 and urgency == "routine":
                matched.append("pediatric_age")
                specialty = "Pediatrics"
                urgency = "urgent"
            elif age >= 65 and urgency == "urgent":
                matched.append("elderly_high_risk")

        return TriageOutput(
            urgency=urgency,
            specialty=specialty,
            matched_rules=matched,
            model_version=self.model_version,
            emergency_recommended=(urgency == "critical"),
        )


default_triage_engine = RuleBasedTriageEngine()
