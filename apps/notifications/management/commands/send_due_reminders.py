import logging

from django.core.management.base import BaseCommand, CommandError

from apps.notifications.services import schedule_birthday_wishes, send_due_reminders

logger = logging.getLogger(__name__)


def send_tour_reminders():
    from apps.tours.services import send_tour_reminders

    return send_tour_reminders()


def send_session_reminders():
    from apps.training.services import send_session_reminders

    return send_session_reminders()


class Command(BaseCommand):
    help = "Send every reminder that is due. Run it every 5 minutes."

    def handle(self, *args, **options):
        failed = []
        # The planning jobs come first, so what they add goes out in the same run.
        for job in (
            schedule_birthday_wishes,
            send_tour_reminders,
            send_session_reminders,
        ):
            try:
                job()
            except Exception:
                logger.exception("%s failed", job.__name__)
                failed.append(job.__name__)
        sent = send_due_reminders()
        self.stdout.write(f"Sent {sent} reminder{'' if sent == 1 else 's'}.")
        if failed:
            raise CommandError(f"Did not finish: {', '.join(failed)}. See the log.")
