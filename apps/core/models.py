import os
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .tax import STATES, validate_gstin
from .utils import working_hours


class PrivateStorage(FileSystemStorage):
    """Files outside MEDIA_ROOT, with addresses that go through ProtectedMediaView."""

    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        return "/private-media/"


def private_storage():
    return PrivateStorage()


class TimeStampedModel(models.Model):
    """Abstract parent of most GainzFit models."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SiteSetting(models.Model):
    """One row of gym-wide details, edited in the admin."""

    gym_name = models.CharField(max_length=80, default="GainzFit")
    logo = models.ImageField(upload_to="site/", blank=True)
    phone = models.CharField(max_length=20, blank=True)
    whatsapp = models.CharField(
        max_length=20,
        blank=True,
        help_text="With country code, for example 919876543210",
    )
    email = models.EmailField(blank=True)
    gst_number = models.CharField("GST number", max_length=15, blank=True)
    gst_rate_confirmed = models.BooleanField(
        "GST rates confirmed",
        default=False,
        help_text="Tick it when an accountant has checked all GST rates. Until then "
        "the dashboard of the admins shows a warning.",
    )
    instagram = models.URLField(blank=True)
    facebook = models.URLField(blank=True)
    youtube = models.URLField(blank=True)

    def __str__(self):
        return self.gym_name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]


class TaxRegistration(TimeStampedModel):
    """The GST registration of the company in one state."""

    legal_name = models.CharField(max_length=150)
    gstin = models.CharField(
        "GSTIN", max_length=15, unique=True, validators=[validate_gstin]
    )
    state_code = models.CharField("state", max_length=2, choices=STATES)
    address = models.CharField(max_length=300)
    invoice_prefix = models.CharField(
        max_length=2,
        unique=True,
        validators=[
            RegexValidator(r"^[A-Z0-9]{2}$", "Use two capital letters or digits.")
        ],
        help_text="Two characters, for example KA. It makes the number "
        "KA/2026-27/00001, and the law allows 16 characters.",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["state_code"]

    def __str__(self):
        return f"{self.gstin}, {self.get_state_code_display()}"

    def clean(self):
        errors = {}
        if self.gstin and self.state_code and self.gstin[:2] != self.state_code:
            errors["state_code"] = "The GSTIN belongs to another state."
        if self.invoice_prefix in ("GF", "GC"):
            errors["invoice_prefix"] = "The old invoices use this one. Choose another."
        old = type(self).objects.filter(pk=self.pk).first()
        if old and old.invoice_prefix != self.invoice_prefix and old.invoices.exists():
            errors["invoice_prefix"] = "Invoices with this prefix exist already."
        if errors:
            raise ValidationError(errors)

    def next_invoice_number(self, day) -> str:
        from apps.billing.models import Invoice, financial_year, next_number

        series = f"{self.invoice_prefix}/{financial_year(day)}/"
        return next_number(Invoice, series, digits=5)

    def next_credit_note_number(self, day) -> str:
        """An own series: KAC/2026-27/0001."""
        from apps.billing.models import CreditNote, financial_year, next_number

        return next_number(CreditNote, f"{self.invoice_prefix}C/{financial_year(day)}/")


class Amenity(TimeStampedModel):
    name = models.CharField(max_length=60, unique=True)
    icon = models.CharField(max_length=8, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "amenities"

    def __str__(self):
        return self.name


class Branch(TimeStampedModel):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True)
    city = models.CharField(max_length=60, db_index=True)
    area = models.CharField(max_length=80)
    address = models.CharField(max_length=250)
    tax_registration = models.ForeignKey(
        TaxRegistration,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="branches",
        help_text="Its name, address and GSTIN stand on the invoices of this branch",
    )
    phone = models.CharField(max_length=20, blank=True)
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    opening_hours = models.JSONField(
        default=dict,
        blank=True,
        help_text='Weekday number (0 = Monday) to hours: {"0": ["05:00", "23:00"]}',
    )
    is_24x7 = models.BooleanField("open 24x7", default=False)
    capacity = models.PositiveIntegerField(
        default=100, validators=[MinValueValidator(1)]
    )
    amenities = models.ManyToManyField(Amenity, blank=True, related_name="branches")
    cover = models.ImageField(upload_to="branches/", blank=True)

    class Meta:
        ordering = ["city", "name"]
        verbose_name_plural = "branches"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("core:branch_detail", args=[self.slug])

    def is_open_now(self):
        if self.is_24x7:
            return True
        now = timezone.localtime()
        hours = self.opening_hours.get(str(now.weekday()))
        return bool(hours) and hours[0] <= now.strftime("%H:%M") < hours[1]

    def occupancy_percent(self):
        inside = self.checkins.filter(checked_out_at__isnull=True).count()
        return min(100, round(inside * 100 / self.capacity))


class Testimonial(TimeStampedModel):
    name = models.CharField(max_length=80)
    before_image = models.ImageField(upload_to="stories/", blank=True)
    after_image = models.ImageField(upload_to="stories/", blank=True)
    story = models.TextField()
    kg_change = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True
    )
    months = models.PositiveSmallIntegerField(null=True, blank=True)
    is_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class FAQ(TimeStampedModel):
    category = models.CharField(max_length=60)
    question = models.CharField(max_length=200)
    answer = models.TextField()
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["category", "order", "id"]
        verbose_name = "FAQ"

    def __str__(self):
        return self.question


def new_contact_reference():
    return "MSG-" + secrets.token_hex(3).upper()


class ContactMessage(TimeStampedModel):
    class Topic(models.TextChoices):
        QUESTION = "QUESTION", "A question"
        MEMBERSHIP = "MEMBERSHIP", "Membership and plans"
        PAYMENT = "PAYMENT", "Payments and refunds"
        COMPLAINT = "COMPLAINT", "A complaint"
        FRANCHISE = "FRANCHISE", "Opening a franchise"
        OTHER = "OTHER", "Something else"

    ANSWER_HOURS = 8

    name = models.CharField(max_length=80)
    email = models.EmailField()
    phone = models.CharField(max_length=15, blank=True)
    topic = models.CharField(
        max_length=12, choices=Topic.choices, default=Topic.QUESTION
    )
    branch = models.ForeignKey(
        Branch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_messages",
    )
    message = models.TextField(max_length=2000)
    reference = models.CharField(
        max_length=12, unique=True, null=True, blank=True, editable=False
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_messages",
    )
    answered_at = models.DateTimeField(null=True, blank=True)
    is_resolved = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.created_at:%d %b %Y})"

    def save(self, *args, **kwargs):
        if not self.reference and self._state.adding:
            self.reference = new_contact_reference()
        super().save(*args, **kwargs)

    @property
    def is_late(self):
        """True when nobody answered within 8 working hours."""
        waited = working_hours(self.created_at, timezone.now())
        return not self.is_resolved and waited >= self.ANSWER_HOURS


class CareerOpening(TimeStampedModel):
    title = models.CharField(max_length=100)
    branch = models.ForeignKey(
        Branch, on_delete=models.CASCADE, null=True, blank=True, related_name="openings"
    )
    description = models.TextField()
    is_open = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title
