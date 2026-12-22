"""Demo data: preferences and a few messages."""

from datetime import time, timedelta

from django.urls import reverse
from django.utils import timezone

from .models import Notification, NotificationPreference
from .services import notify

UNREAD = 3


def load(ctx):
    people = [
        *ctx.staff.values(),
        *(trainer.user for trainer in ctx.trainers),
        *(member.user for member in ctx.members),
    ]
    for user in people:
        # The demo addresses do not exist, so nothing is mailed to them.
        NotificationPreference.objects.get_or_create(
            user=user,
            defaults={
                "email_on": False,
                "quiet_start": time(22),
                "quiet_end": time(7),
            },
        )
    for user, title, message, link in (
        (
            ctx.members[0].user,
            "Welcome to GainzFit",
            "Choose which messages you want, and when we should stay quiet.",
            reverse("notifications:preferences"),
        ),
        (
            ctx.trainers[0].user,
            "Welcome to the team",
            "Members can find you on the trainers page now.",
            ctx.trainers[0].get_absolute_url(),
        ),
    ):
        if user.notifications.filter(title=title).exists():
            continue
        # What the history above produced has been read, except the last few.
        recent = user.notifications.values_list("pk", flat=True)[:UNREAD]
        user.notifications.exclude(pk__in=list(recent)).update(is_read=True)
        first = notify(user, title, message, link)
        Notification.objects.filter(pk=first.pk).update(
            created_at=timezone.now() - timedelta(days=60), is_read=True
        )
