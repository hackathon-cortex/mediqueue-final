"""NEWS2-style Early Warning Score (EWS) interface and deterministic rule implementation."""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class EwsOutput:
    """Computed early-warning score and risk band (decision support only)."""

    total_score: int
    risk_level: str
    breakdown: dict[str, int]
    model_version: str


class EarlyWarningScorer(Protocol):
    """Pluggable interface for ICU/ward early-warning risk scoring."""

    model_version: str

    def score(
        self,
        *,
        resp_rate: int,
        spo2: int,
        bp_sys: int,
        pulse_bpm: int,
        temp_c: float,
        consciousness: str = "alert",
        on_supplemental_o2: bool = False,
    ) -> EwsOutput:
        """Calculate EWS points and clinical risk band."""
        ...


class News2EarlyWarningScorer:
    """Rule-based NEWS2 physiological early-warning scorer (REQUIRES CLINICAL SIGN-OFF)."""

    model_version: str = "news2-v1"

    def score(
        self,
        *,
        resp_rate: int,
        spo2: int,
        bp_sys: int,
        pulse_bpm: int,
        temp_c: float,
        consciousness: str = "alert",
        on_supplemental_o2: bool = False,
    ) -> EwsOutput:
        pts: dict[str, int] = {}

        if resp_rate <= 8 or resp_rate >= 25:
            pts["resp_rate"] = 3
        elif 21 <= resp_rate <= 24:
            pts["resp_rate"] = 2
        elif 9 <= resp_rate <= 11:
            pts["resp_rate"] = 1
        else:
            pts["resp_rate"] = 0

        if spo2 <= 91:
            pts["spo2"] = 3
        elif 92 <= spo2 <= 93:
            pts["spo2"] = 2
        elif 94 <= spo2 <= 95:
            pts["spo2"] = 1
        else:
            pts["spo2"] = 0

        pts["supplemental_o2"] = 2 if on_supplemental_o2 else 0

        if bp_sys <= 90 or bp_sys >= 220:
            pts["bp_sys"] = 3
        elif 91 <= bp_sys <= 100:
            pts["bp_sys"] = 2
        elif 101 <= bp_sys <= 110:
            pts["bp_sys"] = 1
        else:
            pts["bp_sys"] = 0

        if pulse_bpm <= 40 or pulse_bpm >= 131:
            pts["pulse_bpm"] = 3
        elif 111 <= pulse_bpm <= 130:
            pts["pulse_bpm"] = 2
        elif (41 <= pulse_bpm <= 50) or (91 <= pulse_bpm <= 110):
            pts["pulse_bpm"] = 1
        else:
            pts["pulse_bpm"] = 0

        if temp_c <= 35.0:
            pts["temp_c"] = 3
        elif temp_c >= 39.1:
            pts["temp_c"] = 2
        elif (35.1 <= temp_c <= 36.0) or (38.1 <= temp_c <= 39.0):
            pts["temp_c"] = 1
        else:
            pts["temp_c"] = 0

        pts["consciousness"] = 0 if consciousness.lower() == "alert" else 3

        total = sum(pts.values())
        any_three = any(v == 3 for v in pts.values())
        if total >= 7:
            risk = "high"
        elif total >= 5:
            risk = "medium"
        elif any_three:
            risk = "low_medium"
        else:
            risk = "low"

        return EwsOutput(
            total_score=total,
            risk_level=risk,
            breakdown=pts,
            model_version=self.model_version,
        )


default_ews_scorer: EarlyWarningScorer = News2EarlyWarningScorer()


def serialize_ews_output(ews: EwsOutput) -> dict[str, Any]:
    """Serialize EWS result to JSON-safe dictionary."""
    return {
        "total_score": ews.total_score,
        "risk_level": ews.risk_level,
        "breakdown": ews.breakdown,
        "model_version": ews.model_version,
    }
