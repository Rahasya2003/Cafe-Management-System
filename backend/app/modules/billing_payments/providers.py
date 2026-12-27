from __future__ import annotations

import hashlib
import hmac
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal

import razorpay

from app.core.config import get_settings
from app.core.errors import AppError


@dataclass(frozen=True)
class GatewayOrder:
    provider: str
    provider_order_id: str
    amount_paise: int
    currency: str
    key_id: str | None = None


class PaymentProvider(ABC):
    @abstractmethod
    def create_order(self, amount: Decimal, currency: str, receipt: str) -> GatewayOrder:
        raise NotImplementedError

    @abstractmethod
    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        raise NotImplementedError


class MockPaymentProvider(PaymentProvider):
    """Default zero-key provider for local dev and automated testing."""

    def create_order(self, amount: Decimal, currency: str, receipt: str) -> GatewayOrder:
        amount_paise = int((amount * 100).to_integral_value())
        return GatewayOrder(
            provider="MOCK",
            provider_order_id=f"order_mock_{uuid.uuid4().hex[:16]}",
            amount_paise=amount_paise,
            currency=currency,
            key_id="mock_key_id",
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        secret = (get_settings().razorpay_webhook_secret or "mock_webhook_secret").encode("utf-8")
        expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)


class RazorpayPaymentProvider(PaymentProvider):
    def __init__(self, key_id: str, key_secret: str, webhook_secret: str) -> None:
        if not key_id or not key_secret:
            raise AppError(
                500,
                "RAZORPAY_NOT_CONFIGURED",
                "RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET must be set for sandbox/live mode.",
            )
        self.key_id = key_id
        self.webhook_secret = webhook_secret
        self.client = razorpay.Client(auth=(key_id, key_secret))

    def create_order(self, amount: Decimal, currency: str, receipt: str) -> GatewayOrder:
        amount_paise = int((amount * 100).to_integral_value())
        order = self.client.order.create(
            {"amount": amount_paise, "currency": currency, "receipt": receipt[:40]}
        )
        return GatewayOrder(
            provider="RAZORPAY",
            provider_order_id=order["id"],
            amount_paise=amount_paise,
            currency=currency,
            key_id=self.key_id,
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        if not self.webhook_secret:
            return False
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)


def get_payment_provider() -> PaymentProvider:
    settings = get_settings()
    if settings.payments_mode in {"sandbox", "live"}:
        return RazorpayPaymentProvider(
            key_id=settings.razorpay_key_id,
            key_secret=settings.razorpay_key_secret,
            webhook_secret=settings.razorpay_webhook_secret,
        )
    return MockPaymentProvider()
