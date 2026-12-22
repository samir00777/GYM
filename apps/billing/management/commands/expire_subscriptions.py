from django.core.management.base import BaseCommand

from apps.billing import services


class Command(BaseCommand):
    help = (
        "Run once a day: resumes finished freezes, closes old memberships and unpaid "
        "checkouts, prepares renewals and plans the reminders a week before the end."
    )

    def handle(self, *args, **options):
        # Freezes first: a freeze that ended today keeps its membership running.
        for label, job in (
            ("freezes ended", services.resume_finished_freezes),
            ("memberships expired", services.expire_memberships),
            ("unpaid checkouts closed", services.close_unpaid_checkouts),
            ("renewals prepared", services.prepare_renewals),
            ("reminders planned", services.schedule_ending_reminders),
        ):
            self.stdout.write(f"{job()} {label}")
