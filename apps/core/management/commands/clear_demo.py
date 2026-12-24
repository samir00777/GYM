from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.administration.samples import clear_samples


class Command(BaseCommand):
    help = (
        "Delete the sample people, sales and activity of seed_demo. Branches, plans, "
        "timetable, trainers, exercises, articles and shop stay. Make a backup first."
    )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Sample data is only for development (DEBUG=True).")
        try:
            done = clear_samples()
        except ValueError as error:
            raise CommandError(error) from error
        for name, count in done.items():
            self.stdout.write(f"  {name:<14}{count}")
        self.stdout.write(self.style.SUCCESS("The sample data is gone."))
