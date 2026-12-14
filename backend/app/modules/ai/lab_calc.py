"""Deterministic AI laboratory calculation service (eGFR, LDL, anion gap, indices, flags)."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LabCalculationOutput:
    """Derived values and abnormal/critical flags produced from raw lab inputs."""

    derived_values: dict[str, Any]
    flags: list[dict[str, Any]]
    critical_flags: list[str]
    model_version: str


# Default clinical ranges (REQUIRES CLINICAL SIGN-OFF)
DEFAULT_LAB_RANGES: dict[str, dict[str, float]] = {
    "creatinine_mg_dl": {"ref_min": 0.6, "ref_max": 1.3, "crit_min": 0.2, "crit_max": 5.0},
    "egfr_ml_min": {"ref_min": 60.0, "ref_max": 150.0, "crit_min": 15.0, "crit_max": 999.0},
    "potassium_meq_l": {"ref_min": 3.5, "ref_max": 5.1, "crit_min": 2.5, "crit_max": 6.2},
    "sodium_meq_l": {"ref_min": 135.0, "ref_max": 145.0, "crit_min": 120.0, "crit_max": 160.0},
    "ldl_mg_dl": {"ref_min": 0.0, "ref_max": 130.0, "crit_min": 0.0, "crit_max": 300.0},
    "anion_gap_meq_l": {"ref_min": 8.0, "ref_max": 16.0, "crit_min": 2.0, "crit_max": 25.0},
    "hemoglobin_g_dl": {"ref_min": 12.0, "ref_max": 17.5, "crit_min": 7.0, "crit_max": 21.0},
    "glucose_mg_dl": {"ref_min": 70.0, "ref_max": 140.0, "crit_min": 45.0, "crit_max": 450.0},
}


class LabCalculationService:
    """Deterministic derived-value calculator and range flagger. Decision support only."""

    model_version: str = "lab-calc-v1"

    def calculate(
        self,
        *,
        raw_values: dict[str, float],
        age: int | None = None,
        gender: str = "other",
        custom_ranges: dict[str, dict[str, float]] | None = None,
    ) -> LabCalculationOutput:
        derived: dict[str, Any] = {}

        # 1. eGFR (CKD-EPI 2021 race-free approximation)
        cr = raw_values.get("creatinine_mg_dl")
        if cr is not None and cr > 0:
            eff_age = age if age is not None and age > 0 else 40
            is_female = gender.lower() == "female"
            kappa = 0.7 if is_female else 0.9
            alpha = -0.241 if is_female else -0.302
            sex_mult = 1.012 if is_female else 1.0
            ratio = cr / kappa
            egfr = 142.0 * (min(ratio, 1.0) ** alpha) * (max(ratio, 1.0) ** -1.2) * (0.9938 ** eff_age) * sex_mult
            derived["egfr_ml_min"] = round(egfr, 1)

        # 2. LDL (Friedewald formula)
        tc = raw_values.get("total_cholesterol_mg_dl")
        hdl = raw_values.get("hdl_mg_dl")
        tg = raw_values.get("triglycerides_mg_dl")
        if tc is not None and hdl is not None and tg is not None:
            if tg < 400:
                derived["ldl_mg_dl"] = round(tc - hdl - (tg / 5.0), 1)
                derived["vldl_mg_dl"] = round(tg / 5.0, 1)
            else:
                derived["ldl_note"] = "Triglycerides >= 400; Friedewald formula invalid"

        # 3. Anion Gap
        na = raw_values.get("sodium_meq_l")
        cl = raw_values.get("chloride_meq_l")
        hco3 = raw_values.get("bicarbonate_meq_l")
        if na is not None and cl is not None and hco3 is not None:
            k = raw_values.get("potassium_meq_l", 0.0)
            derived["anion_gap_meq_l"] = round((na + k) - (cl + hco3), 1)

        # 4. Corrected Calcium
        ca = raw_values.get("calcium_mg_dl")
        alb = raw_values.get("albumin_g_dl")
        if ca is not None and alb is not None:
            derived["corrected_calcium_mg_dl"] = round(ca + 0.8 * (4.0 - alb), 2)

        # 5. Red Blood Cell Indices (MCV, MCH, MCHC)
        hb = raw_values.get("hemoglobin_g_dl")
        hct = raw_values.get("hematocrit_pct")
        rbc = raw_values.get("rbc_million_ul")
        if hct is not None and rbc is not None and rbc > 0:
            derived["mcv_fl"] = round((hct * 10.0) / rbc, 1)
        if hb is not None and rbc is not None and rbc > 0:
            derived["mch_pg"] = round((hb * 10.0) / rbc, 1)
        if hb is not None and hct is not None and hct > 0:
            derived["mchc_g_dl"] = round((hb * 100.0) / hct, 1)

        # 6. Flag abnormal & critical values against configurable ranges
        ranges = {**DEFAULT_LAB_RANGES, **(custom_ranges or {})}
        combined_numeric: dict[str, float] = {}
        for k, v in {**raw_values, **derived}.items():
            if isinstance(v, (int, float)):
                combined_numeric[k] = float(v)

        flags: list[dict[str, Any]] = []
        critical_flags: list[str] = []

        for param, val in combined_numeric.items():
            cfg = ranges.get(param)
            if not cfg:
                continue
            crit_min = cfg.get("crit_min")
            crit_max = cfg.get("crit_max")
            ref_min = cfg.get("ref_min")
            ref_max = cfg.get("ref_max")

            if (crit_min is not None and val < crit_min) or (crit_max is not None and val > crit_max):
                msg = f"{param}={val} CRITICAL (outside {crit_min}-{crit_max})"
                flags.append({"parameter": param, "value": val, "level": "critical", "message": msg})
                critical_flags.append(msg)
            elif (ref_min is not None and val < ref_min) or (ref_max is not None and val > ref_max):
                msg = f"{param}={val} abnormal (ref {ref_min}-{ref_max})"
                flags.append({"parameter": param, "value": val, "level": "abnormal", "message": msg})

        return LabCalculationOutput(
            derived_values=derived,
            flags=flags,
            critical_flags=critical_flags,
            model_version=self.model_version,
        )


default_lab_calculator = LabCalculationService()
