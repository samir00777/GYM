"""Writes the audit log for the models where a change must be traceable.

Only the fields named here are ever stored: no passwords, tokens or health data.
"""

from django.db.models import Model
from django.db.models.signals import (
    post_delete,
    post_save,
    pre_delete,
    pre_save,
)
from django.dispatch import receiver

from .models import Announcement
from .services import log_action, schedule_announcement

TRACKED = {
    "accounts.User": ["role", "is_active", "is_superuser", "home_branch"],
    "accounts.StaffInvite": ["email", "role", "branch"],
    "core.LegalDocument": ["kind", "version", "is_current", "is_checked"],
    "billing.MembershipPlan": [
        "name",
        "tier",
        "plan_type",
        "duration_months",
        "price",
        "joining_fee",
        "gst_percent",
        "access_scope",
        "max_members",
        "includes_classes",
        "guest_passes",
        "freeze_days_allowed",
        "is_active",
    ],
    "attendance.KioskDevice": ["name", "branch", "is_active"],
    "billing.Refund": ["payment", "amount", "reason", "method", "status"],
    "billing.Coupon": [
        "code",
        "discount_type",
        "value",
        "valid_from",
        "valid_to",
        "max_uses",
    ],
    "billing.Subscription": [
        "member",
        "plan",
        "branch",
        "status",
        "start_date",
        "end_date",
        "auto_renew",
    ],
    "billing.Payment": ["member", "purpose", "amount", "method", "status"],
    "billing.MembershipTransfer": ["subscription", "fee", "status"],
    "administration.CommissionRule": ["trainer", "applies_to", "percent"],
}


def _tracked_fields(instance: Model) -> list:
    meta = instance._meta
    return [meta.get_field(name) for name in TRACKED[meta.label]]


def _values(instance: Model) -> dict:
    """Tracked values as the database would store them; expressions are left out."""
    values = {}
    for field in _tracked_fields(instance):
        value = getattr(instance, field.attname)
        if not hasattr(value, "resolve_expression"):
            values[field.name] = field.to_python(value)
    return values


def _text(value):
    return value if value is None or isinstance(value, bool | int) else str(value)


def remember_old_values(sender, instance, raw=False, **kwargs):
    old = None
    if not raw and instance.pk:
        old = sender._default_manager.filter(pk=instance.pk).first()
    instance._audit_old = _values(old) if old else None


def log_save(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if raw:
        return
    new = _values(instance)
    if created:
        # Members sign themselves up all day; only staff accounts are worth an entry.
        if sender._meta.label != "accounts.User" or instance.role != "MEMBER":
            log_action(
                "CREATE",
                sender.__name__,
                instance.pk,
                {name: [None, _text(value)] for name, value in new.items()},
            )
        return
    old = getattr(instance, "_audit_old", None) or {}
    changes = {}
    for field in _tracked_fields(instance):
        name = field.name
        if update_fields is not None and not {name, field.attname} & set(update_fields):
            continue
        if name in old and name in new and old[name] != new[name]:
            changes[name] = [_text(old[name]), _text(new[name])]
    if changes:
        log_action("UPDATE", sender.__name__, instance.pk, changes)


def log_delete(sender, instance, **kwargs):
    # Before the delete, so an account that removes itself can still be the actor
    # until the database clears the link.
    log_action("DELETE", sender.__name__, instance.pk)


for label in TRACKED:
    uid = f"audit:{label}"
    pre_save.connect(remember_old_values, sender=label, dispatch_uid=uid)
    post_save.connect(log_save, sender=label, dispatch_uid=uid)
    pre_delete.connect(log_delete, sender=label, dispatch_uid=uid)


@receiver(post_save, sender="billing.Invoice")
def log_payment_paid(sender, instance, created, raw=False, **kwargs):
    """Payment.mark_paid() updates the row without a save; its invoice marks the moment."""
    if created and not raw:
        log_action(
            "UPDATE",
            "Payment",
            instance.payment_id,
            {"status": ["CREATED", "PAID"], "invoice": [None, instance.number]},
        )


@receiver(post_save, sender=Announcement)
def plan_announcement(sender, instance, raw=False, **kwargs):
    if not raw:
        schedule_announcement(instance)


@receiver(post_delete, sender=Announcement)
def forget_announcement(sender, instance, **kwargs):
    from apps.notifications.models import Reminder

    Reminder.objects.filter(
        dedupe_key__startswith=f"announcement:{instance.pk}:", sent=False
    ).delete()
