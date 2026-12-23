"""Secrets that the site must read again, unlike passwords, are stored encrypted."""

import base64
from hashlib import sha256

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings


def _box() -> MultiFernet:
    # The first key writes. Older keys can still read, so the SECRET_KEY can change.
    return MultiFernet(
        Fernet(base64.urlsafe_b64encode(sha256(f"stored:{key}".encode()).digest()))
        for key in (settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS)
    )


def encrypt(text: str) -> str:
    return _box().encrypt(text.encode()).decode()


def decrypt(text: str) -> str:
    """The text again, or "" when no key of this site wrote it."""
    try:
        return _box().decrypt(text.encode()).decode()
    except InvalidToken:
        return ""
