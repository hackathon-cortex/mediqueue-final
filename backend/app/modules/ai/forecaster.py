"""Pluggable hospital load forecaster interface and seasonal rule-based implementation."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Protocol


@dataclass(frozen=True)
class ForecastPoint:
    """Single day forecast output."""

    forecast_date: str
    predicted_opd_visits: int
    predicted_bed_occupancy_pct: float
    predicted_lab_orders: int
    predicted_pharmacy_dispenses: int


class Forecaster(Protocol):
    """Interface for hospital demand & capacity forecasting."""

    model_version: str

    def forecast(
        self,
        *,
        baseline_opd: int,
        baseline_occ_pct: float,
        days_ahead: int = 7,
    ) -> list[ForecastPoint]:
        """Generate daily capacity & demand projections."""
        ...


class SeasonalForecaster:
    """Deterministic seasonal + weekday multiplier forecaster (decision support)."""

    model_version: str = "seasonal-forecast-v1"

    def forecast(
        self,
        *,
        baseline_opd: int,
        baseline_occ_pct: float,
        days_ahead: int = 7,
    ) -> list[ForecastPoint]:
        base_opd = max(baseline_opd, 15)
        base_occ = max(baseline_occ_pct, 45.0)
        today = date.today()
        # Seasonal multiplier (monsoon/winter respiratory load in India)
        month = today.month
        seasonal_mult = 1.2 if month in (7, 8, 9, 11, 12, 1) else 1.0
        weekday_mults = [1.18, 1.10, 1.05, 1.04, 1.08, 0.95, 0.65]

        points: list[ForecastPoint] = []
        for i in range(1, days_ahead + 1):
            d = today + timedelta(days=i)
            mult = seasonal_mult * weekday_mults[d.weekday()]
            opd = int(round(base_opd * mult))
            occ = round(min(98.0, base_occ * (0.95 + 0.08 * weekday_mults[d.weekday()])), 1)
            points.append(
                ForecastPoint(
                    forecast_date=d.isoformat(),
                    predicted_opd_visits=opd,
                    predicted_bed_occupancy_pct=occ,
                    predicted_lab_orders=int(round(opd * 0.55)),
                    predicted_pharmacy_dispenses=int(round(opd * 0.85)),
                )
            )
        return points


default_forecaster: Forecaster = SeasonalForecaster()


def serialize_forecast(points: list[ForecastPoint]) -> list[dict[str, Any]]:
    """Serialize ForecastPoint list into JSON-safe dictionaries."""
    return [
        {
            "date": p.forecast_date,
            "opd_visits": p.predicted_opd_visits,
            "bed_occupancy_pct": p.predicted_bed_occupancy_pct,
            "lab_orders": p.predicted_lab_orders,
            "pharmacy_dispenses": p.predicted_pharmacy_dispenses,
        }
        for p in points
    ]
