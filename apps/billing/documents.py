"""Invoices and credit notes as PDF files."""

from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.core.utils import format_inr

from .gateways import DummyGateway
from .models import CreditNote, Invoice, Payment, money


def gst_split(document: Invoice | CreditNote) -> tuple[Decimal, Decimal]:
    """CGST and SGST, one half each. An odd paisa goes to SGST."""
    central = money(document.gst_amount / 2)
    return central, document.gst_amount - central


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

    from .services import describe_payment

    def text(*lines, style="Normal"):
        return Paragraph(
            "<br/>".join(escape(str(x)) for x in lines if x), styles[style]
        )

    site, styles, member = SiteSetting.load(), getSampleStyleSheet(), payment.member
    seller = [site.gym_name]
    if payment.branch:
        seller += [payment.branch.name, payment.branch.address]
    if site.gst_number:
        seller.append(f"GSTIN: {site.gst_number}")
    buyer = ["Billed to"]
    if member:
        user = member.user
        buyer += [user, member.member_code, user.email, user.phone]
    else:
        buyer.append("Counter sale")

    rate = ""
    if payment.purpose != Payment.Purpose.STORE and document.taxable_amount:
        half = document.gst_amount * 50 / document.taxable_amount
        rate = f" ({half.quantize(Decimal('0.1')).normalize():f}%)"
    central, state = gst_split(document)
    description = text(describe_payment(payment).replace("₹", "Rs. "))
    rows = [
        ["Description", "Amount"],
        [description, _rupees(document.taxable_amount)],
        ["Taxable value", _rupees(document.taxable_amount)],
        [f"CGST{rate}", _rupees(central)],
        [f"SGST{rate}", _rupees(state)],
        ["Total", _rupees(document.taxable_amount + document.gst_amount)],
    ]
    table = Table(rows, colWidths=[125 * mm, 45 * mm])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1F5")),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#D9DEE5")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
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
