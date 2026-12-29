from django import template

from apps.members.services import generate_qr_svg
from apps.razorpay_demo import catalog

register = template.Library()


@register.inclusion_tag("razorpay_demo/checkout.html", takes_context=True)
def razorpay_demo_window(context, payment, description=""):
    """The payment window. It stays hidden until razorpay_demo/checkout.js opens it."""
    cards = [
        {
            "number": " ".join(
                number[start : start + 4] for start in range(0, len(number), 4)
            ),
            "network": network,
        }
        for number, network in catalog.TEST_CARDS.items()
    ]
    return {
        "SITE_NAME": context.get("SITE_NAME", "GainzFit"),
        "amount": payment.amount,
        "description": description,
        "cards": cards,
        "qr": generate_qr_svg("Dummy payment. No money is taken."),
        "qr_code": catalog.QR_CODE,
        "upi_apps": catalog.UPI_APPS,
        "upi_ids": (catalog.UPI_SUCCESS, catalog.UPI_FAILURE),
        "popular_banks": catalog.POPULAR_BANKS,
        "other_banks": catalog.OTHER_BANKS,
        "wallets": catalog.WALLETS,
        "pay_later": catalog.PAY_LATER,
        "emi_banks": catalog.EMI_BANKS,
        "emi_plans": catalog.emi_plans(payment.amount),
        "emi_rate": catalog.EMI_YEARLY_RATE,
    }
