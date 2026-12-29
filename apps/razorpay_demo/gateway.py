"""Connects the site to the dummy provider.

The class inherits everything from the real RazorpayGateway: the order, the signature,
the search for lost payments and refunds. Only _ask() differs. The real one calls
api.razorpay.com, this one calls services.py in this folder. So whatever works here
works in the same way with real keys: set PAYMENT_GATEWAY=razorpay in .env.
"""

import re

from django.utils.crypto import salted_hmac

from apps.billing.gateways import GatewayError, RazorpayGateway, _sign

PAYMENTS_OF_ORDER = re.compile(r"/orders/(\w+)/payments$")
REFUND_OF_PAYMENT = re.compile(r"/payments/(\w+)/refund$")


class RazorpayDemoGateway(RazorpayGateway):
    name = "razorpay_demo"
    takes_real_money = False
    methods = {**RazorpayGateway.methods, "WALLET": "wallet", "PAY_LATER": "paylater"}

    def __init__(self):
        self.key_id = "rzp_test_dummy"
        # Made from SECRET_KEY, so nobody outside can sign a payment.
        self.key_secret = salted_hmac("razorpay_demo", "key").hexdigest()

    def _ask(self, url: str, body: dict | None = None, **headers) -> dict:
        from . import services

        try:
            if url == self.orders_url:
                return services.create_order(**body)
            if found := PAYMENTS_OF_ORDER.search(url):
                return services.order_payments(found[1])
            if found := REFUND_OF_PAYMENT.search(url):
                return services.create_refund(found[1], body["amount"], body["receipt"])
        except services.DemoError as error:
            raise GatewayError(
                f"Razorpay did not accept the request: {error.description}"
            ) from error
        raise GatewayError(f"The dummy Razorpay does not know {url}")

    def verify_webhook(self, raw_body: bytes, signature: str) -> bool:
        return False  # The dummy sends no webhooks, so every message is a fake.

    def success_answer(self, payment) -> dict:
        """What Razorpay gives to the browser after a payment, with its signature."""
        order_id, payment_id = payment.order.order_id, payment.payment_id
        return {
            "razorpay_payment_id": payment_id,
            "razorpay_order_id": order_id,
            "razorpay_signature": _sign(
                self.key_secret, f"{order_id}|{payment_id}".encode()
            ),
        }
