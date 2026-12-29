import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models, transaction
from django.db.models import F
from django.utils import timezone

from apps.core.models import TimeStampedModel, private_storage
from apps.core.tax import STATES, price_from_total, whole_rupees

PAISE = Decimal("0.01")


def money(value) -> Decimal:
    return Decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


def add_months(day: date, months: int) -> date:
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def financial_year(day: date) -> str:
    """In India it starts on 1 April: 2026-27."""
    year = day.year if day.month >= 4 else day.year - 1
    return f"{year}-{(year + 1) % 100:02d}"


def next_number(model, series: str, digits: int = 4) -> str:
    """The number after the last one of this series, without a gap."""
    numbers = model.objects.filter(number__startswith=series).values_list(
        "number", flat=True
    )
    last = max((int(number.rsplit("/", 1)[1]) for number in numbers), default=0)
    return f"{series}{last + 1:0{digits}d}"


class MembershipPlan(TimeStampedModel):
    class Tier(models.TextChoices):
        CLASSIC = "CLASSIC", "Classic"
        PRO = "PRO", "Pro"
        ELITE = "ELITE", "Elite"

    class PlanType(models.TextChoices):
        REGULAR = "REGULAR", "Regular"
        STUDENT = "STUDENT", "Student"
        COUPLE = "COUPLE", "Couple"
        FAMILY = "FAMILY", "Family"
        CORPORATE = "CORPORATE", "Corporate"

    class AccessScope(models.TextChoices):
        HOME = "HOME", "Home branch"
        CITY = "CITY", "All branches in your city"
        ALL = "ALL", "All branches"

    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90, unique=True)
    tier = models.CharField(max_length=10, choices=Tier.choices)
    plan_type = models.CharField(
        max_length=10, choices=PlanType.choices, default=PlanType.REGULAR
    )
    duration_months = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)]
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="Before GST",
    )
    joining_fee = models.DecimalField(
        max_digits=8, decimal_places=2, default=0, validators=[MinValueValidator(0)]
    )
    gst_percent = models.DecimalField(
        "GST percent", max_digits=4, decimal_places=2, default=Decimal("18")
    )
    sac_or_hsn = models.CharField(
        "SAC or HSN code",
        max_length=8,
        blank=True,
        validators=[RegexValidator(r"^\d{4,8}$", "Use 4 to 8 digits.")],
        help_text="Stands on the invoice. Your accountant knows it.",
    )
    access_scope = models.CharField(
        max_length=5, choices=AccessScope.choices, default=AccessScope.HOME
    )
    max_members = models.PositiveSmallIntegerField(
        default=1, help_text="People covered, payer included"
    )
    includes_classes = models.BooleanField(default=False)
    guest_passes = models.PositiveSmallIntegerField(default=0)
    freeze_days_allowed = models.PositiveSmallIntegerField(default=0)
    features = models.JSONField(
        default=list, blank=True, help_text='["Locker", "Sauna"]'
    )
    is_popular = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["duration_months", "price"]

    def __str__(self):
        return self.name

    def price_with_gst(self):
        """What the member pays, in whole rupees."""
        return whole_rupees(self.price * (1 + self.gst_percent / 100))

    def monthly_equivalent(self):
        return money(self.price_with_gst() / self.duration_months)


class Subscription(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for payment"
        ACTIVE = "ACTIVE", "Active"
        FROZEN = "FROZEN", "Frozen"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="subscriptions"
    )
    plan = models.ForeignKey(
        MembershipPlan, on_delete=models.PROTECT, related_name="subscriptions"
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, related_name="subscriptions"
    )
    payer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paid_subscriptions",
    )
    payment = models.ForeignKey(
        "billing.Payment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscriptions",
    )
    start_date = models.DateField()
    end_date = models.DateField(db_index=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    auto_renew = models.BooleanField(default=False)
    freeze_days_used = models.PositiveSmallIntegerField(default=0)
    frozen_from = models.DateField(null=True, blank=True)
    frozen_until = models.DateField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-end_date"]

    def __str__(self):
        return f"{self.member}: {self.plan}"

    def days_left(self):
        return max(0, (self.end_date - timezone.localdate()).days)

    def is_frozen_today(self):
        return bool(
            self.frozen_from
            and self.frozen_until
            and self.frozen_from <= timezone.localdate() < self.frozen_until
        )

    def is_active(self):
        today = timezone.localdate()
        return (
            self.status in (self.Status.ACTIVE, self.Status.FROZEN)
            and self.start_date <= today <= self.end_date
            and not self.is_frozen_today()
        )

    def freeze(self, start_date, days):
        """Pause for days from start_date; the end date moves back by as much."""
        if self.status != self.Status.ACTIVE:
            raise ValueError("Only an active membership can be frozen.")
        if days < 1 or self.freeze_days_used + days > self.plan.freeze_days_allowed:
            left = max(0, self.plan.freeze_days_allowed - self.freeze_days_used)
            raise ValueError(f"You have {left} freeze days left on this plan.")
        self.frozen_from = start_date
        self.frozen_until = start_date + timedelta(days=days)
        self.freeze_days_used += days
        self.end_date += timedelta(days=days)
        self.status = self.Status.FROZEN
        self.save()

    def unfreeze(self):
        """Resume today and give back the freeze days that were not used."""
        if self.status != self.Status.FROZEN:
            return
        today = timezone.localdate()
        unused = max(0, (self.frozen_until - max(today, self.frozen_from)).days)
        self.freeze_days_used -= min(unused, self.freeze_days_used)
        self.end_date -= timedelta(days=unused)
        self.frozen_from = self.frozen_until = None
        self.status = self.Status.ACTIVE
        self.save()

    def cancel(self, reason=""):
        self.status = self.Status.CANCELLED
        self.auto_renew = False
        self.cancel_reason = reason
        self.save()

    def renew(self):
        """A new pending subscription that starts when this one ends."""
        start = max(timezone.localdate(), self.end_date + timedelta(days=1))
        return Subscription.objects.create(
            member=self.member,
            plan=self.plan,
            branch=self.branch,
            payer=self.payer,
            start_date=start,
            end_date=add_months(start, self.plan.duration_months) - timedelta(days=1),
        )


class Coupon(TimeStampedModel):
    class DiscountType(models.TextChoices):
        PERCENT = "PERCENT", "Percent"
        FLAT = "FLAT", "Rupees off"

    code = models.CharField(max_length=20, unique=True)
    discount_type = models.CharField(max_length=10, choices=DiscountType.choices)
    value = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(0)]
    )
    valid_from = models.DateField()
    valid_to = models.DateField()
    max_uses = models.PositiveIntegerField(default=100)
    used_count = models.PositiveIntegerField(default=0)
    plans = models.ManyToManyField(
        MembershipPlan,
        blank=True,
        related_name="coupons",
        help_text="Empty means every plan",
    )

    class Meta:
        ordering = ["-valid_to"]

    def __str__(self):
        return self.code

    def is_valid(self, plan=None):
        if not self.valid_from <= timezone.localdate() <= self.valid_to:
            return False
        if self.used_count >= self.max_uses:
            return False
        return (
            plan is None
            or not self.plans.exists()
            or self.plans.filter(pk=plan.pk).exists()
        )

    def apply(self, amount):
        """Amount after the discount, never below zero."""
        if self.discount_type == self.DiscountType.PERCENT:
            amount -= amount * min(self.value, Decimal(100)) / 100
        else:
            amount -= self.value
        return money(max(amount, Decimal(0)))


class Payment(TimeStampedModel):
    class Purpose(models.TextChoices):
        MEMBERSHIP = "MEMBERSHIP", "Membership"
        CLASS_PACK = "CLASS_PACK", "Class pack"
        PT = "PT", "Personal training"
        STORE = "STORE", "Store order"
        GIFT_CARD = "GIFT_CARD", "Gift card"
        TRANSFER = "TRANSFER", "Membership transfer"

    class Method(models.TextChoices):
        UPI = "UPI", "UPI"
        CARD = "CARD", "Card"
        NET_BANKING = "NET_BANKING", "Net banking"
        EMI = "EMI", "EMI"
        CASH = "CASH", "Cash"
        WALLET = "WALLET", "Wallet"
        PAY_LATER = "PAY_LATER", "Pay later"

    class Status(models.TextChoices):
        CREATED = "CREATED", "Started"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        PARTLY_REFUNDED = "PARTLY_REFUNDED", "Partly refunded"
        REFUNDED = "REFUNDED", "Refunded"
        DISPUTED = "DISPUTED", "Disputed"

    # Not asked in the checkout. People find these in the window of the provider.
    IN_WINDOW_ONLY = (Method.WALLET, Method.PAY_LATER)
    # The money is here, and what was bought still belongs to the member.
    MONEY_IN = (Status.PAID, Status.PARTLY_REFUNDED, Status.DISPUTED)
    # The gateway of sales made by "manage.py test_members": counted, but no money.
    TEST_MEMBER = "test-member"

    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    purpose = models.CharField(max_length=12, choices=Purpose.choices)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="GST included",
    )
    gst_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    method = models.CharField(max_length=12, choices=Method.choices, default=Method.UPI)
    gateway = models.CharField(max_length=20, default="dummy")
    gateway_order_id = models.CharField(max_length=80, blank=True, db_index=True)
    gateway_payment_id = models.CharField(max_length=80, blank=True)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.CREATED, db_index=True
    )
    failure_reason = models.CharField(max_length=300, blank=True)
    needs_check = models.BooleanField(
        default=False, help_text="A person must look at this payment"
    )
    refunded_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    class_pack = models.ForeignKey(
        "billing.ClassPack",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    fulfilled_at = models.DateTimeField(
        null=True, blank=True, help_text="When the member got what was paid for"
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"{self.get_purpose_display()} ₹{self.amount} ({self.get_status_display()})"
        )

    @property
    def is_test(self):
        """No money was taken: the test service, or a sale of a test member."""
        return self.gateway in (*settings.TEST_GATEWAYS, self.TEST_MEMBER)

    def mark_paid(self, gateway_payment_id=""):
        """Mark as paid once. Returns False if it was already paid."""
        now = timezone.now()
        updated = Payment.objects.filter(
            pk=self.pk, status__in=[self.Status.CREATED, self.Status.FAILED]
        ).update(
            status=self.Status.PAID,
            paid_at=now,
            gateway_payment_id=gateway_payment_id,
            failure_reason="",
        )
        self.refresh_from_db()
        return bool(updated)


class WebhookEvent(TimeStampedModel):
    """A message from the payment provider. Each one is saved first and used once."""

    gateway = models.CharField(max_length=20)
    event_id = models.CharField(max_length=100)
    event_type = models.CharField(max_length=60, blank=True)
    payload = models.JSONField(default=dict)
    signature_ok = models.BooleanField(default=False)
    received_at = models.DateTimeField(default=timezone.now)
    processed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-received_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["gateway", "event_id"], name="one_row_per_webhook_event"
            )
        ]

    def __str__(self):
        return f"{self.event_type} {self.event_id}"

    def mark_processed(self, note=""):
        self.processed_at, self.error = timezone.now(), note[:300]
        self.save()


class Invoice(TimeStampedModel):
    payment = models.OneToOneField(
        Payment, on_delete=models.PROTECT, related_name="invoice"
    )
    number = models.CharField(max_length=20, unique=True, editable=False)
    taxable_amount = models.DecimalField(max_digits=10, decimal_places=2)
    gst_amount = models.DecimalField(max_digits=10, decimal_places=2)
    registration = models.ForeignKey(
        "core.TaxRegistration",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    place_of_supply = models.CharField(max_length=2, choices=STATES, blank=True)
    customer_name = models.CharField(max_length=150, blank=True)
    customer_gstin = models.CharField("customer's GSTIN", max_length=15, blank=True)
    pdf = models.FileField(upload_to="invoices/", storage=private_storage, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = self.generate_number()
        super().save(*args, **kwargs)

    def generate_number(self):
        """Next number of the registration and financial year.

        KA/2026-27/00001, or GF/2026-27/0001 for a branch without a registration.
        """
        day = timezone.localdate(self.payment.paid_at)
        if self.registration:
            return self.registration.next_invoice_number(day)
        return next_number(Invoice, f"GF/{financial_year(day)}/")


class Refund(TimeStampedModel):
    """Money that goes back to the member, from the question to the credit note."""

    class Reason(models.TextChoices):
        DUPLICATE = "DUPLICATE", "Paid twice"
        NOT_STARTED = "NOT_STARTED", "Not started yet"
        MEDICAL = "MEDICAL", "Medical reason"
        CLASS_CANCELLED = "CLASS_CANCELLED", "The gym cancelled"
        TRANSFER_FAILED = "TRANSFER_FAILED", "Transfer not possible"
        GOODS_RETURNED = "GOODS_RETURNED", "Goods returned"
        GOODWILL = "GOODWILL", "Goodwill"
        OTHER = "OTHER", "Another reason"

    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "Waits for a decision"
        APPROVED = "APPROVED", "Approved"
        PROCESSING = "PROCESSING", "On its way"
        DONE = "DONE", "Paid back"
        FAILED = "FAILED", "Failed"
        REJECTED = "REJECTED", "Not approved"

    class Method(models.TextChoices):
        ORIGINAL = "ORIGINAL", "The way it was paid"
        CASH = "CASH", "Cash at the front desk"
        WALLET = "WALLET", "Shop credit as a gift card"

    # These take part of the payment. A failed or refused one does not.
    COUNTED = (Status.REQUESTED, Status.APPROVED, Status.PROCESSING, Status.DONE)

    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name="refunds"
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(PAISE)]
    )
    reason = models.CharField(max_length=16, choices=Reason.choices)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.REQUESTED, db_index=True
    )
    method = models.CharField(
        max_length=8, choices=Method.choices, default=Method.ORIGINAL
    )
    end_product = models.BooleanField(
        default=True, help_text="Take back what was bought"
    )
    ends_on = models.DateField(
        null=True, blank=True, help_text="Last day of a membership. Empty means today"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="refunds_requested",
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="refunds_decided",
    )
    gateway_refund_id = models.CharField(max_length=80, blank=True, db_index=True)
    error = models.CharField(max_length=300, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"₹{self.amount} back for payment {self.payment_id}"

    @property
    def reference(self):
        """Our name for it at the provider. The same name is never paid twice."""
        return f"gainzfit-refund-{self.pk}"

    def approve(self, user):
        self.status, self.decided_by = self.Status.APPROVED, user
        self.save()

    def reject(self, user, note=""):
        self.status, self.decided_by = self.Status.REJECTED, user
        self.error = note[:300]
        self.save()

    def complete(self):
        self.status, self.done_at, self.error = self.Status.DONE, timezone.now(), ""
        self.save()


class CreditNote(TimeStampedModel):
    """The document for a refund. It corrects an invoice, which itself never changes."""

    refund = models.OneToOneField(
        Refund, on_delete=models.PROTECT, related_name="credit_note"
    )
    number = models.CharField(max_length=20, unique=True, editable=False)
    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="credit_notes"
    )
    taxable_amount = models.DecimalField(max_digits=10, decimal_places=2)
    gst_amount = models.DecimalField(max_digits=10, decimal_places=2)
    pdf = models.FileField(
        upload_to="credit-notes/", storage=private_storage, blank=True
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = self.generate_number()
        super().save(*args, **kwargs)

    def generate_number(self):
        """Next number of the financial year, for example GC/2026-27/0001."""
        day = timezone.localdate(self.refund.done_at)
        if self.invoice.registration:
            return self.invoice.registration.next_credit_note_number(day)
        return next_number(CreditNote, f"GC/{financial_year(day)}/")


class ClassPack(TimeStampedModel):
    name = models.CharField(max_length=80)
    credits = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="Before GST",
    )
    gst_percent = models.DecimalField(
        "GST percent",
        max_digits=4,
        decimal_places=2,
        default=Decimal("18"),
        validators=[MaxValueValidator(100)],
    )
    sac_or_hsn = models.CharField(
        "SAC or HSN code",
        max_length=8,
        blank=True,
        validators=[RegexValidator(r"^\d{4,8}$", "Use 4 to 8 digits.")],
        help_text="Stands on the invoice. Your accountant knows it.",
    )
    validity_days = models.PositiveSmallIntegerField(default=60)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["price"]

    def __str__(self):
        return self.name


class CreditWallet(TimeStampedModel):
    member = models.OneToOneField(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="credit_wallet"
    )
    balance = models.PositiveIntegerField(default=0)
    expires_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["member"]

    def __str__(self):
        return f"{self.member}: {self.balance} credits"

    def available(self):
        if self.expires_on and self.expires_on < timezone.localdate():
            return 0
        return self.balance

    def add(self, credits, validity_days=None):
        """Add credits. Expired ones are dropped first; the expiry only moves later."""
        self.balance = self.available() + credits
        if validity_days:
            expiry = timezone.localdate() + timedelta(days=validity_days)
            self.expires_on = max(self.expires_on or expiry, expiry)
        self.save()

    def spend(self, credits=1):
        """Take credits. Returns False when there are not enough."""
        if self.available() < credits:
            return False
        updated = CreditWallet.objects.filter(pk=self.pk, balance__gte=credits).update(
            balance=F("balance") - credits
        )
        self.refresh_from_db()
        return bool(updated)


class Referral(TimeStampedModel):
    referrer = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="referrals_made"
    )
    referred = models.OneToOneField(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="referral_received",
    )
    reward_given = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.referrer} referred {self.referred}"


class MembershipTransfer(TimeStampedModel):
    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "Requested"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    subscription = models.ForeignKey(
        Subscription, on_delete=models.CASCADE, related_name="transfers"
    )
    to_email = models.EmailField()
    fee = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("500"), help_text="Before GST"
    )
    payment = models.OneToOneField(
        Payment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transfer",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.REQUESTED
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.subscription} to {self.to_email}"

    def approve(self):
        """Move the membership to the member who has to_email."""
        from apps.members.models import MemberProfile

        if self.status != self.Status.REQUESTED:
            return False
        new_member = MemberProfile.objects.filter(
            user__email__iexact=self.to_email
        ).first()
        if new_member is None or new_member.active_subscription():
            return False
        self.subscription.member = new_member
        self.subscription.save(update_fields=["member", "updated_at"])
        self.status = self.Status.APPROVED
        self.save(update_fields=["status", "updated_at"])
        return True


class TaxChange(TimeStampedModel):
    """A new GST rate from a date on. Orders and invoices from before never change."""

    class Scope(models.TextChoices):
        MEMBERSHIPS = "MEMBERSHIPS", "Memberships and class packs"
        TRAINING = "TRAINING", "Personal training"
        SHOP = "SHOP", "Shop products"

    rate = models.DecimalField(
        "new GST percent",
        max_digits=4,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(50)],
    )
    valid_from = models.DateField()
    scope = models.CharField("for", max_length=12, choices=Scope.choices)
    category = models.ForeignKey(
        "store.ProductCategory",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
        help_text="Only this group of the shop. Empty means all products",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    applied_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-valid_from", "-pk"]

    def __str__(self):
        return f"{self.rate.normalize():f}% for {self.get_scope_display()}"

    def clean(self):
        if self.valid_from and self.valid_from < timezone.localdate():
            raise ValidationError({"valid_from": "Choose today or a later day."})
        if self.category_id and self.scope != self.Scope.SHOP:
            raise ValidationError({"category": "Only the shop has product groups."})

    def items(self) -> list:
        """Everything that gets the new rate."""
        from apps.store.models import Product
        from apps.training.models import PTPackage

        if self.scope == self.Scope.MEMBERSHIPS:
            return [*MembershipPlan.objects.all(), *ClassPack.objects.all()]
        if self.scope == self.Scope.TRAINING:
            return list(PTPackage.objects.all())
        products = Product.objects.all()
        return list(
            products.filter(category=self.category) if self.category else products
        )

    @transaction.atomic
    def apply(self) -> bool:
        """Set the rate once. The price before tax stays, so people pay the difference."""
        if not TaxChange.objects.filter(pk=self.pk, applied_at=None).update(
            applied_at=timezone.now()
        ):
            return False
        for item in self.items():
            # Plans and packs keep the price before tax, the others the price with it.
            if self.scope == self.Scope.MEMBERSHIPS:
                names = ["price"] + ["joining_fee"] * hasattr(item, "joining_fee")
                for name in names:
                    total = whole_rupees(getattr(item, name) * (1 + self.rate / 100))
                    setattr(item, name, price_from_total(total, self.rate))
            else:
                before = item.price * 100 / (100 + item.gst_percent)
                item.price = whole_rupees(before * (1 + self.rate / 100))
                if self.scope == self.Scope.SHOP and item.mrp:
                    item.price = min(item.price, item.mrp)
            item.gst_percent = self.rate
            item.save()
        self.refresh_from_db()
        return True
