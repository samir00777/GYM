from django.core.management.base import BaseCommand

from apps.attendance.services import close_forgotten_visits, take_occupancy_snapshot
from apps.core.models import Branch


class Command(BaseCommand):
    help = (
        "Run every 15 minutes: checks out visits left open for too long and stores "
        "how many people are inside each branch."
    )

    def handle(self, *args, **options):
        self.stdout.write(f"{close_forgotten_visits()} visits closed")
        for branch in Branch.objects.all():
            take_occupancy_snapshot(branch)
