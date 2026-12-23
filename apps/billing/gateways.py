"""Payment providers. settings.PAYMENT_GATEWAY names the one in use."""

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings


class GatewayError(Exception):
    """The provider could not be reached or refused the order."""


@dataclass(frozen=True)
class ProviderPayment:
    """One try to pay an order, as the provider reports it."""

    id: str
    order_id: str
    amount: Decimal
    currency: str = "INR"
    status: str = "captured"  # created, authorized, captured, refunded or failed
    error: str = ""


@dataclass(frozen=True)
class ProviderRefund:
    """Money on its way back, as the provider reports it."""

    id: str
    payment_id: str
    amount: Decimal
    status: str = "processed"  # pending, processed or failed
    reference: str = ""


@dataclass(frozen=True)
class GatewayEvent:
    """What a webhook says. An empty kind is a message that does not matter here."""

    kind: str = ""  # paid, failed, refund or dispute
    payment: ProviderPayment | None = None
    refund: ProviderRefund | None = None
    dispute: str = ""  # open, won, lost or closed


def _sign(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _same(secret: str, message: bytes, given: str) -> bool:
    """Whether given is the signature of message. An empty secret signs nothing."""
    return bool(secret) and hmac.compare_digest(
        _sign(secret, message).encode(), given.encode()
    )


class PaymentGateway:
    """Base class for payment providers."""

    name = ""
    takes_real_money = True
    signature_header = "X-Signature"
    event_id_header = "X-Event-Id"

    def create_order(self, payment) -> str:
        """Open an order for payment.amount with the provider. Returns its id."""
        raise NotImplementedError

    def verify(self, payment, data) -> bool:
        """Whether data (what the pay page posted) proves that payment was paid."""
        raise NotImplementedError

    def payment_id(self, data) -> str:
        """The provider's id of the payment, to store after verify()."""
        return ""

    def checkout_data(self, payment) -> dict:
        """What the pay page needs to open the provider's own window."""
        return {}

    def verify_webhook(self, raw_body: bytes, signature: str) -> bool:
        """Whether this message really comes from the provider."""
        raise NotImplementedError

    def parse_webhook(self, payload: dict) -> GatewayEvent:
        """The message of the provider in the words of this site."""
        raise NotImplementedError

    def fetch_order_payments(self, order_id: str) -> list[ProviderPayment]:
        """Every try to pay this order, so an open payment can be settled."""
        raise NotImplementedError

    def refund(self, payment, amount: Decimal, reference: str) -> ProviderRefund:
        """Send money back. The same reference never pays back twice."""
        raise NotImplementedError


class DummyGateway(PaymentGateway):
    """Always succeeds. For development and tests only: no money is taken."""

    name = "dummy"
    takes_real_money = False

    def create_order(self, payment) -> str:
        return f"dummy_{uuid.uuid4().hex}"

    def verify(self, payment, data) -> bool:
        return data.get("order_id") == payment.gateway_order_id

    def payment_id(self, data) -> str:
        return f"dummy_pay_{uuid.uuid4().hex[:16]}"

    def verify_webhook(self, raw_body: bytes, signature: str) -> bool:
        return _same(settings.SECRET_KEY, raw_body, signature)

    def parse_webhook(self, payload: dict) -> GatewayEvent:
        """{"event": "paid", "id": "x", "order_id": "dummy_1", "amount": "1180"}"""
        paid = ProviderPayment(
            payload["id"], payload["order_id"], Decimal(payload["amount"])
        )
        return GatewayEvent(payload["event"], paid)

    def fetch_order_payments(self, order_id: str) -> list[ProviderPayment]:
        return []

    def refund(self, payment, amount: Decimal, reference: str) -> ProviderRefund:
        return ProviderRefund(
            f"dummy_{reference}", payment.gateway_payment_id, amount, "processed"
        )


class RazorpayGateway(PaymentGateway):
    """Razorpay Standard Checkout. The keys come from .env.

    Written after https://razorpay.com/docs/webhooks/ and /docs/api/, December 2026.
    """

    name = "razorpay"
    signature_header = "X-Razorpay-Signature"
    event_id_header = "X-Razorpay-Event-Id"
    api_url = "https://api.razorpay.com/v1"
    orders_url = f"{api_url}/orders"
    disputes = {
        "payment.dispute.created": "open",
        "payment.dispute.under_review": "open",
        "payment.dispute.action_required": "open",
        "payment.dispute.won": "won",
        "payment.dispute.lost": "lost",
        "payment.dispute.closed": "closed",
    }
    methods = {
        "UPI": "upi",
        "CARD": "card",
        "NET_BANKING": "netbanking",
        "EMI": "emi",
    }

    def __init__(self):
        self.key_id = settings.RAZORPAY_KEY_ID
        self.key_secret = settings.RAZORPAY_KEY_SECRET

    def _ask(self, url: str, body: dict | None = None, **headers) -> dict:
        """GET url, or POST body to it. Every problem becomes a GatewayError."""
        if not self.key_id or not self.key_secret:
            raise GatewayError("The Razorpay keys are missing from .env.")
        login = base64.b64encode(f"{self.key_id}:{self.key_secret}".encode()).decode()
        request = urllib.request.Request(
            url,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"Basic {login}",
                "Content-Type": "application/json",
                **headers,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            raise GatewayError(
                f"Razorpay did not accept the request: {self._why(error)}"
            ) from error
        except (OSError, ValueError) as error:
            raise GatewayError("Razorpay did not accept the request.") from error
        if not isinstance(answer, dict):
            raise GatewayError("Razorpay sent an answer nobody understands.")
        return answer

    @staticmethod
    def _why(error: urllib.error.HTTPError) -> str:
        try:
            return str(json.load(error)["error"]["description"])[:200]
        except (OSError, ValueError, KeyError, TypeError):
            return f"status {error.code}"

    def create_order(self, payment) -> str:
        order = self._ask(
            self.orders_url,
            {
                "amount": int(payment.amount * 100),
                "currency": "INR",
                "receipt": f"payment-{payment.pk}",
            },
        )
        if not order.get("id"):
            raise GatewayError("Razorpay did not accept the order.")
        return order["id"]

    def verify(self, payment, data) -> bool:
        # The order id is ours, not the browser's: a signature made for another
        # (cheaper) order must not pay for this one.
        message = f"{payment.gateway_order_id}|{data.get('razorpay_payment_id', '')}"
        return _same(
            self.key_secret, message.encode(), data.get("razorpay_signature", "")
        )

    def payment_id(self, data) -> str:
        return data.get("razorpay_payment_id", "")[:80]

    def checkout_data(self, payment) -> dict:
        user = payment.member.user if payment.member else None
        return {
            "key": self.key_id,
            "order_id": payment.gateway_order_id,
            "amount": int(payment.amount * 100),
            "currency": "INR",
            "prefill": {
                "name": user.get_full_name() if user else "",
                "email": user.email if user else "",
                "contact": user.phone if user else "",
                "method": self.methods.get(payment.method, ""),
            },
        }

    def verify_webhook(self, raw_body: bytes, signature: str) -> bool:
        return _same(settings.RAZORPAY_WEBHOOK_SECRET, raw_body, signature)

    def parse_webhook(self, payload: dict) -> GatewayEvent:
        name = payload.get("event", "")
        parts = payload.get("payload", {})
        payment = parts.get("payment", {}).get("entity")
        paid = self._payment(payment) if payment else None
        if name in ("payment.captured", "order.paid"):
            return GatewayEvent("paid", paid)
        if name == "payment.failed":
            return GatewayEvent("failed", paid)
        if name in ("refund.processed", "refund.failed"):
            return GatewayEvent(
                "refund", paid, refund=self._refund(parts["refund"]["entity"])
            )
        if name in self.disputes:
            return GatewayEvent("dispute", paid, dispute=self.disputes[name])
        return GatewayEvent()

    def fetch_order_payments(self, order_id: str) -> list[ProviderPayment]:
        found = self._ask(f"{self.orders_url}/{quote(order_id, safe='')}/payments")
        try:
            return [self._payment(entity) for entity in found["items"]]
        except (KeyError, TypeError, ArithmeticError) as error:
            raise GatewayError("Razorpay sent an answer nobody understands.") from error

    def refund(self, payment, amount: Decimal, reference: str) -> ProviderRefund:
        paid_with = quote(payment.gateway_payment_id, safe="")
        answer = self._ask(
            f"{self.api_url}/payments/{paid_with}/refund",
            {"amount": int(amount * 100), "speed": "normal", "receipt": reference},
            **{"X-Refund-Idempotency": reference},
        )
        try:
            return self._refund(answer)
        except (KeyError, TypeError, ArithmeticError) as error:
            raise GatewayError("Razorpay sent an answer nobody understands.") from error

    @staticmethod
    def _payment(entity: dict) -> ProviderPayment:
        return ProviderPayment(
            id=entity["id"],
            order_id=entity.get("order_id") or "",
            amount=Decimal(entity["amount"]) / 100,
            currency=entity.get("currency") or "",
            status=entity.get("status") or "",
            error=entity.get("error_description") or "",
        )

    @staticmethod
    def _refund(entity: dict) -> ProviderRefund:
        return ProviderRefund(
            id=entity["id"],
            payment_id=entity.get("payment_id") or "",
            amount=Decimal(entity["amount"]) / 100,
            status=entity.get("status") or "",
            reference=entity.get("receipt") or "",
        )
