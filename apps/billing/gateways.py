"""Payment providers. settings.PAYMENT_GATEWAY names the one in use."""

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
import uuid

from django.conf import settings


class GatewayError(Exception):
    """The provider could not be reached or refused the order."""


class PaymentGateway:
    """Base class for payment providers."""

    name = ""
    takes_real_money = True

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


class RazorpayGateway(PaymentGateway):
    """Razorpay Standard Checkout. The keys come from .env."""

    name = "razorpay"
    orders_url = "https://api.razorpay.com/v1/orders"
    methods = {
        "UPI": "upi",
        "CARD": "card",
        "NET_BANKING": "netbanking",
        "EMI": "emi",
    }

    def __init__(self):
        self.key_id = settings.RAZORPAY_KEY_ID
        self.key_secret = settings.RAZORPAY_KEY_SECRET

    def create_order(self, payment) -> str:
        if not self.key_id or not self.key_secret:
            raise GatewayError("The Razorpay keys are missing from .env.")
        login = base64.b64encode(f"{self.key_id}:{self.key_secret}".encode()).decode()
        request = urllib.request.Request(
            self.orders_url,
            data=json.dumps(
                {
                    "amount": int(payment.amount * 100),
                    "currency": "INR",
                    "receipt": f"payment-{payment.pk}",
                }
            ).encode(),
            headers={
                "Authorization": f"Basic {login}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.load(response)["id"]
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as error:
            raise GatewayError("Razorpay did not accept the order.") from error

    def verify(self, payment, data) -> bool:
        # The order id is ours, not the browser's: a signature made for another
        # (cheaper) order must not pay for this one.
        message = f"{payment.gateway_order_id}|{data.get('razorpay_payment_id', '')}"
        expected = hmac.new(
            self.key_secret.encode(), message.encode(), hashlib.sha256
        ).hexdigest()
        given = data.get("razorpay_signature", "")
        return bool(self.key_secret) and hmac.compare_digest(
            expected.encode(), given.encode()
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
