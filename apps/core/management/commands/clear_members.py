from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.administration.samples import clear_members, count_people


class Command(BaseCommand):
    help = (
        "Delete all members who joined before a moment, with their sales and activity. "
        "Without --yes it only counts. The team, the trainers and the gym stay."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--before", required=True, help="For example 2026-12-30T18:00+05:30"
        )
        parser.add_argument("--yes", action="store_true", help="Really delete")

    def handle(self, *args, **options):
        try:
            before = parse_datetime(options["before"])
        except ValueError:
            before = None
        # Newer members are safe, also when this runs again at a later deployment.
        if not before or timezone.is_naive(before) or before > timezone.now():
            raise CommandError("--before needs a past moment with its time zone.")
        self.show("In the database", count_people(before))
        if options["yes"]:
            self.show("Deleted", clear_members(before))
            self.show("Now in the database", count_people(before))

    def show(self, title: str, numbers: dict) -> None:
        self.stdout.write(f"{title}:")
        for name, number in numbers.items():
            self.stdout.write(f"  {name}: {number}")
