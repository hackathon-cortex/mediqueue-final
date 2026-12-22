"""Security regression tests for BUG-003 (production secret validation, webhook isolation, password change)."""

import hashlib
import hmac

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditLog
from app.core.config import Settings, settings
from app.main import create_app
from app.modules.billing.gateway import MockPaymentGateway, RazorpayPaymentGateway
from seed.seed_core import DEV_DEFAULT_PASSWORD, seed_core_data


def test_production_settings_validator_rejects_insecure_defaults() -> None:
    """Production startup refuses default/short SECRET_KEY, default biometric key, DEBUG=True, and empty Razorpay."""
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="short",
            BIOMETRIC_DEVICE_API_KEY="prod-bio-key-strong-123",
        )

    with pytest.raises(ValueError, match="BIOMETRIC_DEVICE_API_KEY"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="x" * 40,
            BIOMETRIC_DEVICE_API_KEY="dev-biometric-key",
        )

    with pytest.raises(ValueError, match="DEBUG"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=True,
            SECRET_KEY="x" * 40,
            BIOMETRIC_DEVICE_API_KEY="prod-bio-key-strong-123",
        )

    with pytest.raises(ValueError, match="RAZORPAY"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="x" * 40,
            BIOMETRIC_DEVICE_API_KEY="prod-bio-key-strong-123",
            PAYMENT_GATEWAY_PROVIDER="razorpay",
            RAZORPAY_KEY_ID="",
            RAZORPAY_KEY_SECRET="",
            RAZORPAY_WEBHOOK_SECRET="",
        )

    valid = Settings(
        _env_file=None,
        APP_ENV="production",
        DEBUG=False,
        SECRET_KEY="prod-secret-value-at-least-32-characters-long",
        BIOMETRIC_DEVICE_API_KEY="prod-bio-key-strong-123",
        PAYMENT_GATEWAY_PROVIDER="razorpay",
        RAZORPAY_KEY_ID="rzp_live_abc123",
        RAZORPAY_KEY_SECRET="rzp_live_sec_xyz",
        RAZORPAY_WEBHOOK_SECRET="rzp_live_wh_987",
    )
    assert valid.APP_ENV == "production"


def test_production_disables_swagger_and_mock_webhook_never_falls_back_to_secret_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In production: OpenAPI/docs routes are disabled and webhook verification never uses SECRET_KEY."""
    monkeypatch.setattr(settings, "APP_ENV", "production")
    prod_app = create_app()
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None
    assert prod_app.openapi_url is None

    payload = b'{"event":"payment.captured"}'
    secret_key_sig = hmac.new(
        settings.SECRET_KEY.encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()
    assert MockPaymentGateway().verify_webhook_signature(
        payload_bytes=payload, signature=secret_key_sig
    ) is False

    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
    assert RazorpayPaymentGateway().verify_webhook_signature(
        payload_bytes=payload, signature=secret_key_sig
    ) is False


@pytest.mark.asyncio
async def test_seed_refuses_default_password_in_production(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """seed_core_data refuses to run in production without a custom SEED_DEFAULT_PASSWORD."""
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "SEED_DEFAULT_PASSWORD", "")
    with pytest.raises(RuntimeError, match="SEED_DEFAULT_PASSWORD"):
        await seed_core_data(db_session)


@pytest.mark.asyncio
async def test_seeded_login_must_change_password_and_change_password_flow(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Seeded user starts with must_change_password=True; change-password clears it, revokes refresh tokens, and audits."""
    login_res = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "password",
            "username": "frontdesk@roshanhospital.in",
            "password": DEV_DEFAULT_PASSWORD,
        },
    )
    assert login_res.status_code == 200
    body = login_res.json()
    assert body["must_change_password"] is True
    old_access = body["access_token"]
    old_refresh = body["refresh_token"]

    # Permission/unauthenticated check
    unauth = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEV_DEFAULT_PASSWORD, "new_password": "NewStrong@2026"},
    )
    assert unauth.status_code == 401

    wrong_pw = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {old_access}"},
        json={"current_password": "WrongPassword!", "new_password": "NewStrong@2026"},
    )
    assert wrong_pw.status_code == 401

    same_pw = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {old_access}"},
        json={"current_password": DEV_DEFAULT_PASSWORD, "new_password": DEV_DEFAULT_PASSWORD},
    )
    assert same_pw.status_code == 400

    # Happy path change-password
    changed = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {old_access}"},
        json={"current_password": DEV_DEFAULT_PASSWORD, "new_password": "NewStrong@2026"},
    )
    assert changed.status_code == 200
    changed_body = changed.json()
    assert changed_body["must_change_password"] is False

    # Prior refresh token is revoked
    ref_res = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert ref_res.status_code == 401

    # Login with new password succeeds with must_change_password=False
    relogin = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "password",
            "username": "frontdesk@roshanhospital.in",
            "password": "NewStrong@2026",
        },
    )
    assert relogin.status_code == 200
    assert relogin.json()["must_change_password"] is False

    # Audit log recorded without leaking password
    audits = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "password_changed")
        )
    ).scalars().all()
    assert len(audits) == 1
    assert "NewStrong@2026" not in str(audits[0].after_data)
