import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.utils.translation import gettext, override, pgettext

PHRASE = re.compile(
    r"\{%\s*translate\s+(?:\"([^\"]+)\"|'([^']+)')(?:\s+context\s+\"([^\"]+)\")?[^%]*%\}"
)


class HindiTests(SimpleTestCase):
    def test_every_marked_phrase_has_hindi(self):
        missing = []
        with override("hi"):
            for path in Path(settings.BASE_DIR, "templates").rglob("*.html"):
                for double, single, context in PHRASE.findall(
                    path.read_text(encoding="utf-8")
                ):
                    text = double or single
                    hindi = pgettext(context, text) if context else gettext(text)
                    if hindi == text:
                        missing.append(f"{path.name}: {text}")
        self.assertEqual(missing, [])
