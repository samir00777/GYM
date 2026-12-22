"""The words nobody may post. Add a word here and every form refuses it."""

import re

from django.core.exceptions import ValidationError

BAD_WORDS = (
    "asshole",
    "bastard",
    "behenchod",
    "bhosdike",
    "bitch",
    "chutiya",
    "cunt",
    "faggot",
    "fuck",
    "fucker",
    "fucking",
    "gaandu",
    "madarchod",
    "motherfucker",
    "nigger",
    "randi",
    "shit",
    "slut",
    "whore",
)
_PATTERN = re.compile(rf"\b({'|'.join(BAD_WORDS)})s?\b", re.IGNORECASE)


def clean_words(text: str) -> str:
    """The text without outer spaces, or a ValidationError if it holds a bad word."""
    text = (text or "").strip()
    found = _PATTERN.search(text)
    if found:
        raise ValidationError(
            f"Please remove the word “{found.group(0)}” and send it again."
        )
    return text
