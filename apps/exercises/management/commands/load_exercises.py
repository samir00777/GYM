import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.exercises.services import LIBRARY_FILE, load_library


class Command(BaseCommand):
    help = "Loads the starter exercise library and the strength standards."

    def add_arguments(self, parser):
        parser.add_argument(
            "--file", type=Path, default=LIBRARY_FILE, help="Another library JSON file"
        )
        parser.add_argument(
            "--update",
            action="store_true",
            help="Refresh the text of library exercises that already exist",
        )

    def handle(self, *args, **options):
        from apps.progress.services import load_strength_standards

        try:
            result = load_library(options["file"], update=options["update"])
        except (OSError, json.JSONDecodeError, KeyError) as error:
            raise CommandError(f"Could not read {options['file']}: {error}") from error
        standards = load_strength_standards()
        self.stdout.write(
            self.style.SUCCESS(
                f"Exercises: {result['created']} added, {result['updated']} updated, "
                f"{result['unchanged']} already there. "
                f"Strength standards: {standards} added."
            )
        )
