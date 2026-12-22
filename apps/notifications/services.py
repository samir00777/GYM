import logging
from datetime import datetime, time, timedelta
from functools import partial

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .channels import EmailChannel, SMSChannel, WhatsAppChannel
from .models import Notification, NotificationPreference, Reminder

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


def notify(
    user, title: str, message: str = "", link: str = "", category: str = "GENERAL"
) -> Notification:
    """Save an in-app notification and send it on the channels the person allows.

    The channels run after the caller's transaction commits, so a failing provider
    never undoes a booking or a payment.
    """
    notification = _save(user, title, message, link, category)
    _dispatch_later(user, title, message, link)
    return notification


def _save(user, title, message, link, category) -> Notification:
    return Notification.objects.create(
        user=user,
        title=str(title)[:120],
        message=str(message)[:300],
        link=str(link)[:200],
        category=category,
    )


def _dispatch_later(user, title, message, link, only=None) -> None:
    transaction.on_commit(
        partial(_dispatch, user, str(title), str(message), str(link), only),
        robust=True,
    )


def dispatch_to_channels(user, title: str, message: str, link: str = "") -> list[str]:
    """Send on every channel the person allows now. Returns the names that worked.

    Quiet hours hold back SMS and WhatsApp. A failing channel is logged, not raised.
    """
    return _dispatch(user, title, message, link)


def _dispatch(user, title, message, link, only=None) -> list[str]:
    if not user.is_active:
        return []
    sent = []
    preference = preference_for(user)
    for name, channel in CHANNELS.items():
        if only and name != only:
            continue
        if not preference.allows(name) or not channel.address(user):
            continue
        try:
            channel.send(user, title, message, link)
        except Exception:
            logger.exception("The %s channel failed for user %s", name, user.pk)
        else:
            sent.append(name)
    return sent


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
    _dispatch_later(reminder.user, title, message, link, only=single)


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
