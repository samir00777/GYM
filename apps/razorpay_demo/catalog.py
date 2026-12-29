"""What the dummy checkout offers: test cards, banks, wallets and monthly plans."""

from decimal import Decimal

# Only these numbers work. They are the test cards that Razorpay publishes, December 2026:
# https://razorpay.com/docs/payments/payments/test-card-details/
TEST_CARDS = {
    "4100280000001007": "Visa",
    "5555510000081006": "Mastercard",
    "6527658900001005": "RuPay",
    "36082800091007": "Diners",
    "340256000401007": "Amex",
}

# https://razorpay.com/docs/payments/payments/test-upi-details/
UPI_SUCCESS, UPI_FAILURE = "success@razorpay", "failure@razorpay"
UPI_APPS = ("Google Pay", "PhonePe", "Paytm", "BHIM")
QR_CODE = "QR code"

POPULAR_BANKS = (
    "State Bank of India",
    "HDFC Bank",
    "ICICI Bank",
    "Axis Bank",
    "Kotak Mahindra Bank",
    "Yes Bank",
)
OTHER_BANKS = (
    "Bank of Baroda",
    "Bank of India",
    "Canara Bank",
    "Federal Bank",
    "IDBI Bank",
    "IDFC First Bank",
    "Indian Bank",
    "IndusInd Bank",
    "Punjab National Bank",
    "Union Bank of India",
)
BANKS = POPULAR_BANKS + OTHER_BANKS
WALLETS = ("PhonePe Wallet", "Mobikwik", "Airtel Payments Bank", "Ola Money")
PAY_LATER = ("LazyPay", "Simpl", "ICICI Bank PayLater")

EMI_BANKS = ("HDFC Bank", "ICICI Bank", "Axis Bank", "State Bank of India")
EMI_MONTHS = (3, 6, 9, 12)
EMI_YEARLY_RATE = Decimal(15)  # percent, an example


def emi_plans(amount: Decimal) -> list[dict]:
    """What a person pays each month, and in all, for every length."""
    rate = EMI_YEARLY_RATE / 1200
    plans = []
    for months in EMI_MONTHS:
        growth = (1 + rate) ** months
        monthly = (amount * rate * growth / (growth - 1)).quantize(Decimal("0.01"))
        plans.append({"months": months, "monthly": monthly, "total": monthly * months})
    return plans
