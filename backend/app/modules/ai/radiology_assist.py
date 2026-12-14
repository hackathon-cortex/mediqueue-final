"""Pluggable AI radiology measurement-assist interface and deterministic mock implementation."""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class RadiologyAiResult:
    """AI measurement output for radiologist review (decision-support only)."""

    measurements: dict[str, Any]
    summary_suggestion: str
    urgent_suspected: bool
    model_version: str


class RadiologyMeasurementAssist(Protocol):
    """Interface for AI measurement assistance on imaging studies."""

    model_version: str

    def measure(self, *, modality: str, study_name: str, notes: str | None = None) -> RadiologyAiResult:
        """Compute quantitative measurement assists without issuing diagnosis."""
        ...


class MockRadiologyMeasurementAssist:
    """Rule-based mock AI measurement service (suggests measurements; radiologist decides)."""

    model_version: str = "rad-assist-v1"

    def measure(self, *, modality: str, study_name: str, notes: str | None = None) -> RadiologyAiResult:
        mod = modality.upper()
        lower_notes = (notes or "").lower()
        urgent = any(k in lower_notes for k in ("bleed", "pneumothorax", "stroke", "fracture", "embolism"))

        if mod == "XRAY":
            measurements = {
                "cardiothoracic_ratio": 0.48,
                "lung_field_symmetry": "symmetric",
                "pleural_effusion_score": 0.05,
            }
        elif mod == "CT":
            measurements = {
                "midline_shift_mm": 0.0 if not urgent else 5.2,
                "lesion_max_diameter_mm": 0.0,
                "attenuation_hu_mean": 34.5,
            }
        elif mod == "MRI":
            measurements = {
                "ventricular_index": 0.27,
                "disc_protrusion_mm": 1.8,
            }
        else:
            measurements = {
                "organ_span_cm": 11.4,
                "fluid_collection_ml": 0.0,
            }

        summary = (
            f"AI assist ({self.model_version}) extracted quantitative metrics for {mod} - {study_name}. "
            "Requires radiologist interpretation and verification."
        )
        return RadiologyAiResult(
            measurements=measurements,
            summary_suggestion=summary,
            urgent_suspected=urgent,
            model_version=self.model_version,
        )


default_radiology_assist = MockRadiologyMeasurementAssist()
