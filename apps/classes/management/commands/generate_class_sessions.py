from django.core.management.base import BaseCommand

from apps.classes.models import ClassSchedule
from apps.classes.services import mark_no_shows


class Command(BaseCommand):
    help = (
        "Run once a day: creates the class sessions of the next 14 days from the "
        "schedules and closes the bookings of finished classes."
    )

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=14)

    def handle(self, *args, **options):
        made = 0
        schedules = ClassSchedule.objects.filter(is_active=True)
        for schedule in schedules.select_related("class_type", "studio", "trainer"):
            made += schedule.generate_sessions(options["days"])
        self.stdout.write(f"{made} sessions created")
        self.stdout.write(f"{mark_no_shows()} no-shows")
