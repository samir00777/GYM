import logging
from base64 import b64encode
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, time, timedelta
from functools import partial

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.translation import get_language

from .channels import EmailChannel, SMSChannel, WhatsAppChannel
from .models import Delivery, Notification, NotificationPreference, Reminder

logger = logging.getLogger(__name__)

CHANNELS = {
    channel.name: channel
    for channel in (EmailChannel(), SMSChannel(), WhatsAppChannel())
}
REMINDER_CATEGORIES = {
    "class_tomorrow": Notification.Category.BOOKING,
    "tour_reminder": Notification.Category.BOOKING,
    "pt_session_soon": Notification.Category.TRAINING,
    "membership_ending": Notification.Category.MEMBERSHIP,
}
BIRTHDAY_HOUR = 9
# A reminder that is this late would only confuse people.
STALE_AFTER = timedelta(hours=24)
# How long one process has to send a message before another may try.
CLAIM = timedelta(minutes=10)
KEEP_DELIVERIES = timedelta(days=90)
_leave_waiting = ContextVar("leave_waiting", default=False)


def notify(
    user,
    title: str,
    message: str = "",
    link: str = "",
    category: str = "GENERAL",
    *,
    skip: str = "",
) -> Notification:
    """Save an in-app notification and send it on the channels the person allows.

    skip names a channel to leave out, when another message there says the same.

    The messages wait in the outbox. They leave after the caller's transaction commits,
    so a failing provider never undoes a booking or a payment.
    """
    notification = _save(user, title, message, link, category)
    _dispatch(user, title, message, link, skip=skip)
    return notification


def _save(user, title, message, link, category) -> Notification:
    return Notification.objects.create(
        user=user,
        title=str(title)[:120],
        message=str(message)[:300],
        link=str(link)[:200],
        category=category,
    )


def dispatch_to_channels(user, title: str, message: str, link: str = "") -> list[str]:
    """Send now on every channel the person allows. Returns the names that worked.

    Quiet hours hold back SMS and WhatsApp. A failing channel is logged, not raised,
    and its message stays in the outbox for another try.
    """
    waiting = _dispatch(user, title, message, link, at_once=False)
    return [delivery.channel for delivery in waiting if send_delivery(delivery)]


def _dispatch(
    user, title, message, link, only=None, skip="", at_once=True
) -> list[Delivery]:
    """Put the message in the outbox once for each channel the person allows."""
    if not user.is_active:
        return []
    preference = preference_for(user)
    return [
        queue_message(
            name,
            channel.address(user),
            user=user,
            template_key="notification",
            at_once=at_once,
            **channel.compose(user, str(title), str(message), str(link)),
        )
        for name, channel in CHANNELS.items()
        if (not only or name == only)
        and name != skip
        and preference.allows(name)
        and channel.address(user)
    ]


# Outbox


def queue_message(
    channel: str,
    address: str,
    subject: str,
    body: str,
    *,
    html: str = "",
    user=None,
    branch=None,
    template_key: str = "",
    attachments=(),
    dedupe_key: str | None = None,
    at_once: bool = True,
) -> Delivery:
    """Every message that leaves the site starts here.

    It is saved with the caller's transaction and tried right after the commit. When
    that fails, send_waiting() tries again. A message with a dedupe_key that is already
    in the outbox is not sent a second time.
    """
    values = {
        "channel": channel,
        "address": address,
        "subject": " ".join(str(subject).split())[:200],
        "body": body,
        "html": html,
        "user": user,
        "branch_id": branch.pk if branch else _branch_id(user),
        "template_key": template_key,
        "language": get_language() or "",
        "attachments": [
            [name, b64encode(_as_bytes(content)).decode(), kind]
            for name, content, kind in attachments
        ],
    }
    if dedupe_key:
        delivery, created = Delivery.objects.get_or_create(
            dedupe_key=dedupe_key, defaults=values
        )
        if not created:
            return delivery
    else:
        delivery = Delivery.objects.create(**values)
    if at_once and not _leave_waiting.get():
        transaction.on_commit(partial(send_delivery, delivery), robust=True)
    return delivery


def _branch_id(user) -> int | None:
    from apps.administration.services import user_branch_id

    try:
        return user_branch_id(user) if user else None
    except ObjectDoesNotExist:  # A member or trainer whose profile is not there yet.
        return None


def _as_bytes(content) -> bytes:
    return content.encode() if isinstance(content, str) else content


@contextmanager
def leave_waiting():
    """Messages queued in here wait for send_due_reminders, so the page answers fast."""
    token = _leave_waiting.set(True)
    try:
        yield
    finally:
        _leave_waiting.reset(token)


def send_delivery(delivery: Delivery) -> bool:
    """Try one waiting message now. Two processes never send the same one twice."""
    now = timezone.now()
    claimed = Delivery.objects.filter(
        pk=delivery.pk, status=Delivery.Status.WAITING, next_try_at__lte=now
    ).update(next_try_at=now + CLAIM)
    if not claimed:
        return False
    delivery.refresh_from_db()
    try:
        provider_id = CHANNELS[delivery.channel].send(delivery)
    except Exception as error:
        logger.exception("Message %s (%s) failed", delivery.pk, delivery.channel)
        delivery.mark_failed(f"{type(error).__name__}: {error}")
        return False
    delivery.mark_sent(provider_id or "")
    return True


def send_waiting() -> int:
    """Send what waits in the outbox and is due. Returns how many went out."""
    now = timezone.now()
    waiting = Delivery.objects.filter(status=Delivery.Status.WAITING)
    late = waiting.filter(next_try_at__lt=now - STALE_AFTER).update(
        status=Delivery.Status.FAILED, error="It waited for more than a day."
    )
    if late:
        logger.error("%s messages waited for more than a day", late)
    due = waiting.filter(next_try_at__lte=now).order_by("next_try_at")
    return sum(send_delivery(delivery) for delivery in due)


def forget_old_deliveries() -> int:
    """Delete finished messages after 90 days, because they hold personal data."""
    old = Delivery.objects.filter(updated_at__lt=timezone.now() - KEEP_DELIVERIES)
    return old.exclude(status=Delivery.Status.WAITING).delete()[0]


def failed_deliveries(user) -> QuerySet:
    """Messages that never left: all for an admin, those of the branch for a manager."""
    failed = Delivery.objects.filter(status=Delivery.Status.FAILED)
    if user.role == "ADMIN":
        return failed
    if user.role != "BRANCH_MANAGER" or not user.home_branch_id:
        return failed.none()
    return failed.filter(branch=user.home_branch_id)


def send_again(delivery: Delivery) -> bool:
    """A person asked for another try, for example after the mail server was fixed."""
    Delivery.objects.filter(pk=delivery.pk, status=Delivery.Status.FAILED).update(
        status=Delivery.Status.WAITING, attempts=0, next_try_at=timezone.now()
    )
    return send_delivery(delivery)


# Reminders and preferences


def preference_for(user) -> NotificationPreference:
    """The saved preferences, or the defaults for a person who never set any."""
    return NotificationPreference.objects.filter(
        user=user
    ).first() or NotificationPreference(user=user)


def schedule_reminder(
    user,
    template_key: str,
    send_at,
    context: dict,
    *,
    channel: str = "all",
    dedupe_key: str | None = None,
) -> Reminder:
    """Plan a message. context holds the finished title, message and link.

    The same dedupe_key moves a waiting reminder instead of adding a second one; one
    that was already sent stays as it is.
    """
    values = {
        "user": user,
        "template_key": template_key,
        "send_at": send_at,
        "context": {key: str(value) for key, value in context.items()},
        "channel": channel,
    }
    if not dedupe_key:
        return Reminder.objects.create(**values)
    with transaction.atomic():
        reminder, created = Reminder.objects.get_or_create(
            dedupe_key=dedupe_key, defaults=values
        )
        if not created and not reminder.sent:
            for name, value in values.items():
                setattr(reminder, name, value)
            reminder.save()
    return reminder


def deliver_reminder(reminder: Reminder) -> None:
    """Send one reminder now. Called once per reminder, by Reminder.send().

    A reminder for a single channel the person has switched off arrives in the app.
    """
    title = reminder.context.get("title") or "Reminder"
    message = reminder.context.get("message", "")
    link = reminder.context.get("link", "")
    single = None if reminder.channel == Reminder.Channel.ALL else reminder.channel
    if single is None or not preference_for(reminder.user).allows(single):
        category = REMINDER_CATEGORIES.get(
            reminder.template_key, Notification.Category.GENERAL
        )
        _save(reminder.user, title, message, link, category)
    _dispatch(reminder.user, title, message, link, only=single)


def send_due_reminders() -> int:
    """Send every reminder whose time has come. Returns how many went out."""
    now = timezone.now()
    waiting = Reminder.objects.filter(sent=False)
    late = waiting.filter(send_at__lt=now - STALE_AFTER).update(sent=True)
    if late:
        logger.warning("%s reminders were over a day late and were not sent", late)
    count = 0
    for reminder in waiting.filter(send_at__lte=now).select_related("user"):
        try:
            with transaction.atomic():
                count += reminder.send()
        except Exception:
            logger.exception("Reminder %s was not sent", reminder.pk)
    return count


def schedule_birthday_wishes(day=None) -> int:
    """Plan one wish a year for each person whose birthday is today."""
    from django.contrib.auth import get_user_model

    day = day or timezone.localdate()
    birthday = Q(date_of_birth__month=day.month, date_of_birth__day=day.day)
    if (day.month, day.day) == (2, 28) and (day + timedelta(days=1)).month == 3:
        birthday |= Q(date_of_birth__month=2, date_of_birth__day=29)
    send_at = timezone.make_aware(datetime.combine(day, time(BIRTHDAY_HOUR)))
    keys = set(
        Reminder.objects.filter(
            dedupe_key__startswith=f"birthday:{day.year}:"
        ).values_list("dedupe_key", flat=True)
    )
    planned = 0
    for user in get_user_model().objects.filter(birthday, is_active=True):
        key = f"birthday:{day.year}:{user.pk}"
        if key in keys:
            continue
        schedule_reminder(
            user,
            "birthday",
            send_at,
            {
                "title": f"Happy birthday, {user.first_name or 'from all of us'}",
                "message": "Have a good day. We look forward to your next workout.",
                "link": "",
            },
            dedupe_key=key,
        )
        planned += 1
    return planned
