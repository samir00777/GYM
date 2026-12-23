"""Invoices and credit notes as PDF files."""

from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from typing import NamedTuple
from xml.sax.saxutils import escape

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.core.tax import STATE_NAMES, UNION_TERRITORIES, price_from_total
from apps.core.utils import format_inr

from .gateways import DummyGateway
from .models import CreditNote, Invoice, Payment, money


class GstSplit(NamedTuple):
    cgst: Decimal
    sgst: Decimal
    igst: Decimal = Decimal(0)


def gst_split(document: Invoice | CreditNote) -> GstSplit:
    """CGST and SGST, one half each, or IGST when the goods go to another state.

    An odd paisa goes to SGST.
    """
    invoice = getattr(document, "invoice", document)
    registration, place = invoice.registration, invoice.place_of_supply
    if registration and place and place != registration.state_code:
        return GstSplit(Decimal(0), Decimal(0), document.gst_amount)
    central = money(document.gst_amount / 2)
    return GstSplit(central, document.gst_amount - central)


def amount_in_words(amount) -> str:
    """Indian way of counting: Rupees One Lakh Twenty Thousand Only."""
    rupees, paise = divmod(int((Decimal(amount) * 100).to_integral_value()), 100)
    text = f"Rupees {_words(rupees) or 'Zero'}"
    if paise:
        text += f" and {_words(paise)} Paise"
    return f"{text} Only"


_ONES = (
    " One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen "
    "Fifteen Sixteen Seventeen Eighteen Nineteen"
).split(" ")
_TENS = "  Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split(" ")


def _words(number: int) -> str:
    if number < 20:
        return _ONES[number]
    if number < 100:
        return f"{_TENS[number // 10]} {_ONES[number % 10]}".strip()
    for size, name in (
        (10_000_000, "Crore"),
        (100_000, "Lakh"),
        (1000, "Thousand"),
        (100, "Hundred"),
    ):
        if number >= size:
            count, rest = divmod(number, size)
            return f"{_words(count)} {name} {_words(rest)}".strip()


class Line(NamedTuple):
    text: str
    code: str
    quantity: int
    rate: Decimal
    taxable: Decimal
    gst: Decimal


def document_lines(document: Invoice | CreditNote) -> list[Line]:
    """What was sold, with its part of the amounts. A credit note shows its share."""
    from .services import describe_payment

    invoice = getattr(document, "invoice", document)
    payment, sold = invoice.payment, []
    order = getattr(payment, "store_order", None)
    if payment.purpose == Payment.Purpose.STORE and order:
        for item in order.items.select_related("product"):
            product = item.product
            sold.append(
                (
                    product.name,
                    product.sac_or_hsn,
                    item.quantity,
                    item.gst_rate(),
                    item.line_total(),
                )
            )
    if not sold:
        rate = Decimal(0)
        if invoice.taxable_amount:
            rate = money(invoice.gst_amount) * 100 / money(invoice.taxable_amount)
            rate = rate.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        text, code = describe_payment(payment), _code(payment)
        sold = [(text, code, 1, rate, money(payment.amount))]
    taxable_left, gst_left = money(document.taxable_amount), money(document.gst_amount)
    total, lines = taxable_left + gst_left, []
    full = sum(price for *_, price in sold)
    for number, (text, code, quantity, rate, price) in enumerate(sold, 1):
        share = money(price * total / full) if full else Decimal(0)
        taxable = price_from_total(share, rate)
        gst = share - taxable
        if number == len(sold):  # The last line takes the odd paise.
            taxable, gst = taxable_left, gst_left
        taxable_left, gst_left = taxable_left - taxable, gst_left - gst
        lines.append(Line(text, code, quantity, rate, taxable, gst))
    return lines


def _code(payment: Payment) -> str:
    """The SAC of a plan, class pack or training package."""
    if payment.purpose == Payment.Purpose.CLASS_PACK and payment.class_pack:
        return payment.class_pack.sac_or_hsn
    if payment.purpose == Payment.Purpose.PT and hasattr(payment, "pt_purchase"):
        return payment.pt_purchase.package.sac_or_hsn
    if payment.purpose == Payment.Purpose.MEMBERSHIP:
        membership = payment.subscriptions.select_related("plan").first()
        return membership.plan.sac_or_hsn if membership else ""
    return ""


def _percent(rate: Decimal) -> str:
    return f"{Decimal(rate).normalize():f}%"


def _rupees(value) -> str:
    # The built-in PDF fonts have no rupee sign.
    return format_inr(value).replace("₹", "Rs. ")


def _render(document, payment: Payment, title: str, facts: list, notes: list) -> bytes:
    """One A4 page: facts on top, seller and buyer, the amounts, then the notes."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    from apps.core.models import SiteSetting

    def text(*lines, style="Normal"):
        return Paragraph(
            "<br/>".join(escape(str(x)) for x in lines if x), styles[style]
        )

    invoice = getattr(document, "invoice", document)
    site, styles, member = SiteSetting.load(), getSampleStyleSheet(), payment.member
    registration, place = invoice.registration, invoice.place_of_supply
    if registration:
        seller = [
            registration.legal_name,
            registration.address,
            f"GSTIN: {registration.gstin}",
        ]
        if payment.branch:
            seller.append(f"Branch: {payment.branch.name}")
    else:
        seller = [site.gym_name]
        if payment.branch:
            seller += [payment.branch.name, payment.branch.address]
        if site.gst_number:
            seller.append(f"GSTIN: {site.gst_number}")
    buyer = ["Billed to"]
    if member:
        user = member.user
        buyer += [invoice.customer_name, user, member.member_code]
        buyer += [user.email, user.phone]
        if invoice.customer_gstin:
            buyer.append(f"GSTIN: {invoice.customer_gstin}")
    else:
        buyer.append("Counter sale")
    order = getattr(payment, "store_order", None)
    if order and order.address:
        buyer.append(f"Delivery: {order.address}, {order.pincode}")
    if place:
        buyer.append(f"Place of supply: {place} {STATE_NAMES[place]}")

    lines = document_lines(document)
    rows = [["Description", "HSN/SAC", "Qty", "Taxable", "GST", "GST amount", "Amount"]]
    for line in lines:
        rows.append(
            [
                text(line.text.replace("₹", "Rs. ")),
                line.code,
                line.quantity,
                _rupees(line.taxable),
                _percent(line.rate),
                _rupees(line.gst),
                _rupees(line.taxable + line.gst),
            ]
        )
    rates = {line.rate for line in lines}
    rate = rates.pop() if len(rates) == 1 else None
    half = f" ({_percent(rate / 2)})" if rate else ""
    split = gst_split(document)
    second = "UTGST" if place in UNION_TERRITORIES else "SGST"
    total = document.taxable_amount + document.gst_amount
    sums = [("Taxable value", document.taxable_amount)]
    if split.igst:
        sums.append((f"IGST ({_percent(rate)})" if rate else "IGST", split.igst))
    else:
        sums += [(f"CGST{half}", split.cgst), (f"{second}{half}", split.sgst)]
    sums.append(("Total", total))
    first_sum = len(rows)
    rows += [[name, "", "", "", "", "", _rupees(value)] for name, value in sums]
    table = Table(
        rows, colWidths=[width * mm for width in (56, 19, 10, 24, 13, 23, 25)]
    )
    table.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1F5")),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#D9DEE5")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                *[("SPAN", (0, row), (5, row)) for row in range(first_sum, len(rows))],
            ]
        )
    )
    notes = [f"Total in words: {amount_in_words(total)}", *notes]
    parties = Table([[text(*seller), text(*buyer)]], colWidths=[85 * mm, 85 * mm])
    parties.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    if payment.gateway == DummyGateway.name:
        notes = [*notes, "Test payment. No money was taken."]
    story = [
        text(title, style="Title"),
        text(*facts),
        Spacer(1, 6 * mm),
        parties,
        Spacer(1, 6 * mm),
        table,
        Spacer(1, 6 * mm),
        *[text(note) for note in notes],
    ]
    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=f"{title} {document.number}",
        author=site.gym_name,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
    ).build(story)
    return buffer.getvalue()


def render_invoice_pdf(invoice: Invoice) -> bytes:
    """The GST invoice as a one-page A4 PDF."""
    payment = invoice.payment
    paid_on = timezone.localtime(payment.paid_at or invoice.created_at)
    return _render(
        invoice,
        payment,
        "Tax invoice",
        [f"Invoice {invoice.number}", f"Date: {paid_on:%d %b %Y}"],
        [f"Paid by {payment.get_method_display()} on {paid_on:%d %b %Y}."],
    )


def render_credit_note_pdf(credit_note: CreditNote) -> bytes:
    """The document that takes back an invoice, or a part of it."""
    refund, invoice = credit_note.refund, credit_note.invoice
    invoiced_on = timezone.localtime(invoice.payment.paid_at or invoice.created_at)
    done_on = timezone.localtime(refund.done_at)
    return _render(
        credit_note,
        invoice.payment,
        "Credit note",
        [
            f"Credit note {credit_note.number}",
            f"Date: {done_on:%d %b %Y}",
            f"For invoice {invoice.number} of {invoiced_on:%d %b %Y}",
        ],
        [f"Reason: {refund.get_reason_display()}. {refund.get_method_display()}."],
    )


def _stored(document, name: str, render) -> bytes:
    """The first PDF is kept, so a document never changes later."""
    if not document.pdf:
        document.pdf.save(name, ContentFile(render(document)))
    with document.pdf.open("rb") as stored:
        return stored.read()


def invoice_filename(invoice: Invoice | CreditNote) -> str:
    return f"{invoice.number.replace('/', '-')}.pdf"


def invoice_pdf(invoice: Invoice) -> bytes:
    return _stored(invoice, invoice_filename(invoice), render_invoice_pdf)


def credit_note_pdf(credit_note: CreditNote) -> bytes:
    return _stored(credit_note, invoice_filename(credit_note), render_credit_note_pdf)
