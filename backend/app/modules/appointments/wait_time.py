"""Wait-time estimator interface and rule-based implementation."""

from abc import ABC, abstractmethod


class WaitTimeEstimator(ABC):
    """Abstract interface for OPD queue wait-time estimation."""

    model_version: str = "base"

    @abstractmethod
    async def estimate_wait_minutes(
        self,
        *,
        position_in_queue: int,
        avg_consult_minutes: int = 12,
        doctor_pace_factor: float = 1.0,
    ) -> int:
        """Return estimated wait time in minutes for a queue position (0-based ahead count)."""


class RuleBasedWaitTimeEstimator(WaitTimeEstimator):
    """Deterministic rule-based wait-time estimator."""

    model_version: str = "wait-rule-v1"

    async def estimate_wait_minutes(
        self,
        *,
        position_in_queue: int,
        avg_consult_minutes: int = 12,
        doctor_pace_factor: float = 1.0,
    ) -> int:
        if position_in_queue <= 0:
            return 0
        return max(1, round(position_in_queue * avg_consult_minutes * doctor_pace_factor))


default_wait_time_estimator = RuleBasedWaitTimeEstimator()
