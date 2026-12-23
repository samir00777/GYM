import logging

from django.core.management.base import BaseCommand, CommandError

from apps.billing.services import apply_due_tax_changes
from apps.notifications.services import (
    forget_old_deliveries,
    schedule_birthday_wishes,
    send_due_reminders,
    send_waiting,
)

logger = logging.getLogger(__name__)


def send_tour_reminders():
    from apps.tours.services import send_tour_reminders

    return send_tour_reminders()


def send_session_reminders():
    from apps.training.services import send_session_reminders

    return send_session_reminders()


class Command(BaseCommand):
    help = "Send reminders that are due and messages that wait. Run it every 5 minutes."

    def handle(self, *args, **options):
        failed = []
        # The planning jobs come first, so what they add goes out in the same run.
        for job in (
            schedule_birthday_wishes,
            send_tour_reminders,
            send_session_reminders,
            forget_old_deliveries,
            apply_due_tax_changes,
        ):
            try:
                job()
            except Exception:
                logger.exception("%s failed", job.__name__)
                failed.append(job.__name__)
        sent = send_due_reminders()
        waiting = send_waiting()
        self.stdout.write(
            f"Sent {sent} reminder{'' if sent == 1 else 's'}. "
            f"Sent {waiting} message{'' if waiting == 1 else 's'} that had to wait."
        )
        if failed:
            raise CommandError(f"Did not finish: {', '.join(failed)}. See the log.")
