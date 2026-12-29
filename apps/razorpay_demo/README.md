# Dummy Razorpay

A payment window that works like Razorpay's checkout, for trying and showing the site. **It takes no money.** It is our
own drawing: it does not use Razorpay's logo or code, and Razorpay has nothing to do with it.

## Try it

1. Log in as a member and open <http://127.0.0.1:8000/billing/>.
2. Choose a plan, press "Continue to payment", then "Pay".
3. Pay in one of these ways:

| Way | It works | It fails |
| --- | --- | --- |
| UPI ID | `success@razorpay` | `failure@razorpay` |
| UPI app or QR | "Approve" on the small phone | "Decline" |
| Card, EMI | a test card, then any OTP of 4 to 10 digits | an OTP of fewer than 4 digits |
| Pay later | any OTP of 4 to 10 digits | an OTP of fewer than 4 digits |
| Netbanking, wallet | "Success" | "Failure" |

The buttons "Visa", "Mastercard" and so on fill in a test card. A real card is refused before its number leaves the
browser. Every order, try and refund is in the admin panel at `/admin/`, under "Settings".

## What happens in a payment

1. The site makes a payment and asks the gateway for an order (`create_order`).
2. "Pay" opens the window (`checkout.js`). The choice goes to `StartPaymentView`.
3. The OTP, or the button on the bank's page, goes to `FinishPaymentView`.
4. When it worked, the answer has a **signature** that only the server can make.
5. The browser sends the signature to `/billing/payment/callback/`. The site checks it, starts the membership and makes the
   invoice. A made-up signature pays nothing.

## Files

| File | Work |
| --- | --- |
| `gateway.py` | Connects the site to this app. Inherits from the real `RazorpayGateway` |
| `services.py` | The logic: orders, tries, OTP rules, refunds |
| `catalog.py` | Test cards, banks, wallets, monthly plans |
| `models.py` | Three tables: orders, payments, refunds |
| `views.py`, `urls.py` | The two addresses that the window calls |
| `templates/razorpay_demo/checkout.html` | The window |
| `static/razorpay_demo/checkout.css` | Its look and all animations |
| `static/razorpay_demo/checkout.js` | Its steps |
| `tests/`, `browser_tests/test_razorpay_demo.py` | The tests |

## Change to the real Razorpay

Set `PAYMENT_GATEWAY=razorpay` and the keys in `.env`. With test keys (`rzp_test_...`) the real one takes no money either.
A live site does not start with the dummy, unless `ALLOW_DUMMY_PAYMENTS=True` says that it is only a show.
