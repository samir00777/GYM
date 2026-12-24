import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.administration.samples import add_test_members, remove_test_members


class Command(BaseCommand):
    help = (
        "Add members with different memberships to every branch to try the admin "
        "panel, or remove them again."
    )

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["add", "remove"])
        parser.add_argument("--per-branch", type=int, default=10)
        parser.add_argument(
            "--logins",
            type=Path,
            help="Where add writes the names, emails and passwords (a CSV file)",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Test members are only for development (DEBUG=True).")
        try:
            if options["action"] == "remove":
                done = remove_test_members()
                self.stdout.write(f"{done['accounts']} test members removed.")
            else:
                self.add(options["per_branch"], options["logins"])
        except (OSError, ValueError) as error:
            raise CommandError(error) from error

    def add(self, per_branch, path):
        if path is None or not 1 <= per_branch <= 100:
            raise CommandError("Use --logins FILE.csv and 1 to 100 per branch.")
        if settings.BASE_DIR in path.resolve().parents:
            raise CommandError("Keep the passwords outside the project folder.")
        # Nobody could sign in without the file, so both succeed or none.
        with transaction.atomic():
            rows = add_test_members(per_branch)
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        self.stdout.write(self.style.SUCCESS(f"{len(rows)} members added."))
