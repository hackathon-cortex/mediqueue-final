"""Accounting sync interface and stub provider for Tally / Zoho Books."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SyncResult:
    """Result of pushing an accounting voucher."""

    success: bool
    error_message: str | None = None


class AccountingSyncProvider(ABC):
    """Abstract accounting software connector."""

    @abstractmethod
    async def push_voucher(
        self,
        *,
        target_system: str,
        entity_type: str,
        payload: dict[str, Any],
        simulate_failure: bool = False,
    ) -> SyncResult:
        """Push an invoice, payment, refund, or credit note to external accounting."""


class StubAccountingSyncProvider(AccountingSyncProvider):
    """Working stub accounting sync adapter with configurable failure simulation for retry testing."""

    async def push_voucher(
        self,
        *,
        target_system: str,
        entity_type: str,
        payload: dict[str, Any],
        simulate_failure: bool = False,
    ) -> SyncResult:
        if simulate_failure:
            return SyncResult(success=False, error_message=f"{target_system} connection timeout (stub)")
        return SyncResult(success=True, error_message=None)


default_accounting_provider = StubAccountingSyncProvider()
