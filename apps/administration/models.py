from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel, private_storage


class AuditLog(TimeStampedModel):
    class Action(models.TextChoices):
        CREATE = "CREATE", "Created"
        UPDATE = "UPDATE", "Changed"
        DELETE = "DELETE", "Deleted"
        EXPORT = "EXPORT", "Exported"
        VIEW = "VIEW", "Read"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=10, choices=Action.choices)
    model_name = models.CharField(max_length=80, db_index=True)
    object_id = models.CharField(max_length=40, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_action_display()} {self.model_name} {self.object_id}"


class Announcement(TimeStampedModel):
    class Audience(models.TextChoices):
        ALL = "ALL", "Everyone"
        MEMBERS = "MEMBERS", "Members"
        TRAINERS = "TRAINERS", "Trainers"
        STAFF = "STAFF", "Staff"

    title = models.CharField(max_length=120)
    body = models.TextField(max_length=2000)
    branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="announcements",
        help_text="Leave empty for all branches",
    )
    audience = models.CharField(
        max_length=10, choices=Audience.choices, default=Audience.ALL
    )
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-starts_at"]

    def __str__(self):
        return self.title

    def is_live(self):
        return self.is_active and self.starts_at <= timezone.now() <= self.ends_at


class EquipmentAsset(TimeStampedModel):
    class Status(models.TextChoices):
        WORKING = "WORKING", "Working"
        OUT_OF_ORDER = "OUT_OF_ORDER", "Out of order"
        RETIRED = "RETIRED", "Retired"

    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="equipment"
    )
    name = models.CharField(max_length=100)
    serial_no = models.CharField(max_length=60, unique=True)
    purchase_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.WORKING
    )
    last_serviced = models.DateField(null=True, blank=True)
    next_service_due = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["branch", "name"]

    def __str__(self):
        return f"{self.name}, {self.branch}"

    def is_service_due(self):
        return bool(
            self.next_service_due and self.next_service_due <= timezone.localdate()
        )


class MaintenanceTicket(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        RESOLVED = "RESOLVED", "Resolved"

    asset = models.ForeignKey(
        EquipmentAsset, on_delete=models.CASCADE, related_name="tickets"
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_tickets",
    )
    description = models.TextField(max_length=1000)
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.OPEN
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.asset.name}: {self.description[:40]}"

    def resolve(self):
        """Close the ticket; the machine works again once no other ticket is open.

        A machine that was retired in the meantime stays retired.
        """
        self.status = self.Status.RESOLVED
        self.resolved_at = timezone.now()
        self.save(update_fields=["status", "resolved_at", "updated_at"])
        if self.asset.status == EquipmentAsset.Status.RETIRED:
            return
        if not self.asset.tickets.exclude(status=self.Status.RESOLVED).exists():
            self.asset.status = EquipmentAsset.Status.WORKING
            self.asset.save(update_fields=["status", "updated_at"])


class StaffShift(TimeStampedModel):
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shifts"
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, related_name="staff_shifts"
    )
    date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["date", "start_time"]

    def __str__(self):
        return f"{self.staff}, {self.date:%d %b} {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class CommissionRule(TimeStampedModel):
    class AppliesTo(models.TextChoices):
        PT = "PT", "Personal training"
        CLASSES = "CLASSES", "Group classes"

    trainer = models.ForeignKey(
        "trainers.TrainerProfile",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="commission_rules",
        help_text="Leave empty for the default rule",
    )
    applies_to = models.CharField(
        max_length=10, choices=AppliesTo.choices, default=AppliesTo.PT
    )
    percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    class Meta:
        ordering = ["applies_to"]
        constraints = [
            models.UniqueConstraint(
                fields=["trainer", "applies_to"],
                name="one_commission_rule",
            )
        ]

    def __str__(self):
        return f"{self.trainer or 'Default'}: {self.percent}% of {self.get_applies_to_display()}"


class ReportExport(TimeStampedModel):
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="report_exports",
    )
    report_type = models.CharField(max_length=40)
    params = models.JSONField(default=dict, blank=True)
    file = models.FileField(upload_to="reports/", storage=private_storage, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.report_type}, {self.created_at:%d %b %Y}"
