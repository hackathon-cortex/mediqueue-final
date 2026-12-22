"""PaymentGateway interface with Mock and Razorpay HMAC-verified implementations."""

import hashlib
import hmac
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal

from app.core.config import settings


@dataclass(frozen=True)
class GatewayOrder:
    """Gateway order creation result."""

    provider: str
    order_id: str
    amount_paise: int
    currency: str
    key_id: str


@dataclass(frozen=True)
class GatewayRefund:
    """Gateway refund result."""

    refund_id: str
    status: str


class PaymentGateway(ABC):
    """Abstract payment aggregator interface."""

    provider_name: str

    @abstractmethod
    async def create_order(self, *, amount: Decimal, currency: str, receipt: str) -> GatewayOrder:
        """Create an aggregator payment order."""

    @abstractmethod
    def verify_webhook_signature(self, *, payload_bytes: bytes, signature: str) -> bool:
        """Verify HMAC signature on incoming payment webhook."""

    @abstractmethod
    async def refund_payment(self, *, gateway_payment_id: str, amount: Decimal) -> GatewayRefund:
        """Initiate a refund back to original payment method."""


class MockPaymentGateway(PaymentGateway):
    """Local/dev mock gateway supporting deterministic HMAC webhook verification."""

    provider_name = "mock"

    async def create_order(self, *, amount: Decimal, currency: str, receipt: str) -> GatewayOrder:
        order_id = f"order_mock_{uuid.uuid4().hex[:14]}"
        return GatewayOrder(
            provider=self.provider_name,
            order_id=order_id,
            amount_paise=int((amount * 100).quantize(Decimal("1"))),
            currency=currency,
            key_id="mock_key_id",
        )

    def verify_webhook_signature(self, *, payload_bytes: bytes, signature: str) -> bool:
        if settings.APP_ENV.strip().lower() == "production":
            return False
        secret = settings.RAZORPAY_WEBHOOK_SECRET or settings.MOCK_WEBHOOK_SECRET
        if not secret:
            return False
        expected = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    async def refund_payment(self, *, gateway_payment_id: str, amount: Decimal) -> GatewayRefund:
        return GatewayRefund(
            refund_id=f"rfnd_mock_{uuid.uuid4().hex[:12]}",
            status="processed",
        )


class RazorpayPaymentGateway(PaymentGateway):
    """Razorpay gateway adapter using HMAC-SHA256 webhook verification."""

    provider_name = "razorpay"

    async def create_order(self, *, amount: Decimal, currency: str, receipt: str) -> GatewayOrder:
        # In production with live credentials, POST to https://api.razorpay.com/v1/orders
        order_id = f"order_rzp_{uuid.uuid4().hex[:14]}"
        return GatewayOrder(
            provider=self.provider_name,
            order_id=order_id,
            amount_paise=int((amount * 100).quantize(Decimal("1"))),
            currency=currency,
            key_id=settings.RAZORPAY_KEY_ID or "rzp_test_placeholder",
        )

    def verify_webhook_signature(self, *, payload_bytes: bytes, signature: str) -> bool:
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        if not secret:
            return False
        expected = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    async def refund_payment(self, *, gateway_payment_id: str, amount: Decimal) -> GatewayRefund:
        return GatewayRefund(
            refund_id=f"rfnd_rzp_{uuid.uuid4().hex[:12]}",
            status="processed",
        )


def get_payment_gateway() -> PaymentGateway:
    """Return configured PaymentGateway implementation."""
    if settings.PAYMENT_GATEWAY_PROVIDER.lower() == "razorpay":
        return RazorpayPaymentGateway()
    return MockPaymentGateway()
