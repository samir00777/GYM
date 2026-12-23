from django.core.management.base import BaseCommand

from apps.billing import webhooks


class Command(BaseCommand):
    help = (
        "Run every 30 minutes: asks the payment provider about open payments and "
        "delivers what was paid. No payment gets lost when a browser closes too early."
    )

    def handle(self, *args, **options):
        count = webhooks.reconcile_open_payments()
        webhooks.write_daily_summary()
        self.stdout.write(
            f"Asked about {count['asked']} open payments: {count['paid']} were paid, "
            f"{count['failed']} failed, {count['unknown']} without an answer. "
            f"Delivered late: {count['delivered']}."
        )
