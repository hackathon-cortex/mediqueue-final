"""WhatsApp and Email notification provider interfaces with working mock/SMTP implementations."""

import logging
import smtplib
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("hms.notifications")


@dataclass(frozen=True)
class DeliveryResult:
    """Result from an external notification provider."""

    success: bool
    provider_message_id: str | None = None
    error_message: str | None = None


class WhatsAppProvider(ABC):
    """Abstract WhatsApp Business template messaging interface."""

    @abstractmethod
    async def send_template(
        self,
        *,
        phone: str,
        template_name: str,
        language: str,
        body_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        """Send a pre-approved WhatsApp template message."""


class MockWhatsAppProvider(WhatsAppProvider):
    """Mock WhatsApp provider logging template dispatches in development/test."""

    async def send_template(
        self,
        *,
        phone: str,
        template_name: str,
        language: str,
        body_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        if simulate_failure:
            return DeliveryResult(success=False, error_message="Mock WhatsApp transient failure")
        msg_id = f"wa_mock_{uuid.uuid4().hex[:12]}"
        logger.info(
            "[MOCK WHATSAPP] to=%s tpl=%s lang=%s id=%s body=%s",
            phone,
            template_name,
            language,
            msg_id,
            body_text,
        )
        return DeliveryResult(success=True, provider_message_id=msg_id)


class EmailProvider(ABC):
    """Abstract email delivery interface."""

    @abstractmethod
    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        """Send an email notification."""


class SmtpEmailProvider(EmailProvider):
    """SMTP email sender with mock mode fallback."""

    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        if simulate_failure:
            return DeliveryResult(success=False, error_message="SMTP connection timeout")

        if settings.EMAIL_PROVIDER.lower() != "smtp":
            msg_id = f"email_mock_{uuid.uuid4().hex[:12]}"
            logger.info("[MOCK EMAIL] to=%s subject=%s id=%s", to_email, subject, msg_id)
            return DeliveryResult(success=True, provider_message_id=msg_id)

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.SMTP_FROM
        msg["To"] = to_email
        msg.set_content(body_text)

        try:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=5) as smtp:
                smtp.send_message(msg)
            return DeliveryResult(success=True, provider_message_id=f"smtp_{uuid.uuid4().hex[:10]}")
        except Exception as exc:
            return DeliveryResult(success=False, error_message=str(exc)[:400])


class SmsProvider(ABC):
    """Abstract SMS delivery interface."""

    @abstractmethod
    async def send_sms(
        self,
        *,
        phone: str,
        body_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        """Send an SMS notification."""


class MockSmsProvider(SmsProvider):
    """Mock SMS provider logging dispatches in development/test."""

    async def send_sms(
        self,
        *,
        phone: str,
        body_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        if simulate_failure:
            return DeliveryResult(success=False, error_message="Mock SMS transient failure")
        msg_id = f"sms_mock_{uuid.uuid4().hex[:12]}"
        logger.info("[MOCK SMS] to=%s id=%s body=%s", phone, msg_id, body_text)
        return DeliveryResult(success=True, provider_message_id=msg_id)


class VoiceCallProvider(ABC):
    """Abstract automated voice alert call interface."""

    @abstractmethod
    async def place_call(
        self,
        *,
        phone: str,
        message_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        """Place an automated voice alert call."""


class MockVoiceCallProvider(VoiceCallProvider):
    """Mock voice call provider logging automated alert calls in development/test."""

    async def place_call(
        self,
        *,
        phone: str,
        message_text: str,
        simulate_failure: bool = False,
    ) -> DeliveryResult:
        if simulate_failure:
            return DeliveryResult(success=False, error_message="Mock Voice Call transient failure")
        call_id = f"call_mock_{uuid.uuid4().hex[:12]}"
        logger.info("[MOCK VOICE CALL] to=%s id=%s message=%s", phone, call_id, message_text)
        return DeliveryResult(success=True, provider_message_id=call_id)


def get_whatsapp_provider() -> WhatsAppProvider:
    """Return configured WhatsApp provider."""
    return MockWhatsAppProvider()


def get_email_provider() -> EmailProvider:
    """Return configured Email provider."""
    return SmtpEmailProvider()


def get_sms_provider() -> SmsProvider:
    """Return configured SMS provider."""
    return MockSmsProvider()


def get_voice_call_provider() -> VoiceCallProvider:
    """Return configured Voice Call provider."""
    return MockVoiceCallProvider()
