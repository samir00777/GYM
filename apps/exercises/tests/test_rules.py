"""The library command says what is wrong with a file it cannot read."""

import tempfile
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase


class LibraryFileTests(TestCase):
    def test_missing_and_broken_files(self):
        with tempfile.TemporaryDirectory() as folder:
            broken = Path(folder) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            for path in (broken, Path(folder) / "missing.json"):
                with self.assertRaisesMessage(CommandError, "Could not read"):
                    call_command("load_exercises", file=str(path))
