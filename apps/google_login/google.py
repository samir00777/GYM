"""Talks to Google. Written after
https://developers.google.com/identity/openid-connect/openid-connect, December 2026.

1. login_address(): the page of Google where the person chooses an account.
2. fetch_person(): Google sent the person back with a code. The server gives the code and
   the client secret to Google and learns who it is. The browser never sees the secret.
"""

import base64
import hashlib
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlencode

from django.conf import settings
from django.utils.crypto import constant_time_compare

logger = logging.getLogger(__name__)

LOGIN_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
NO_ANSWER = "Google did not answer. Please try again, or log in with your email."


class GoogleError(Exception):
    """The login did not work. The text is for the person."""


@dataclass(frozen=True)
class Person:
    google_id: str
    email: str
    name: str
    # Google itself runs this mailbox, so whoever has the account has the address too.
    owns_email: bool


def is_ready() -> bool:
    """Without both keys the button is hidden."""
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def _base64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def login_address(redirect_uri: str, state: str, nonce: str, verifier: str) -> str:
    return f"{LOGIN_URL}?" + urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": _base64(hashlib.sha256(verifier.encode()).digest()),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )


def fetch_person(code: str, redirect_uri: str, nonce: str, verifier: str) -> Person:
    answer = _ask_token(
        {
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        }
    )
    try:
        return _read_token(answer["id_token"], nonce)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        logger.warning("The answer of Google was not accepted: %s", error)
        raise GoogleError(NO_ANSWER) from error


def _ask_token(data: dict) -> dict:
    request = urllib.request.Request(TOKEN_URL, data=urlencode(data).encode())
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        # Google names the problem in one word, for example invalid_client.
        logger.error("Google refused the login: %s", _why(error))
        raise GoogleError(NO_ANSWER) from error
    except (OSError, ValueError) as error:
        logger.error("Google could not be reached: %s", type(error).__name__)
        raise GoogleError(NO_ANSWER) from error


def _why(error: urllib.error.HTTPError) -> str:
    try:
        return str(json.load(error)["error"])[:60]
    except (OSError, ValueError, KeyError, TypeError):
        return f"status {error.code}"


def _read_token(token: str, nonce: str) -> Person:
    """Who the token names. It came straight from Google over HTTPS, in answer to our
    secret, so its signature needs no second check. Everything it says is checked.
    """
    part = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    if claims["iss"] not in ISSUERS:
        raise ValueError("wrong issuer")
    if claims["aud"] != settings.GOOGLE_CLIENT_ID:
        raise ValueError("made for another website")
    if claims["exp"] < time.time():
        raise ValueError("too old")
    if not constant_time_compare(claims["nonce"], nonce):
        raise ValueError("made for another login")
    email = str(claims.get("email", "")).lower()
    if not email or claims.get("email_verified") not in (True, "true"):
        raise GoogleError("Google has not confirmed the email of this account yet.")
    return Person(
        google_id=str(claims["sub"]),
        email=email,
        name=str(claims.get("name", ""))[:120],
        owns_email=email.endswith("@gmail.com") or bool(claims.get("hd")),
    )
