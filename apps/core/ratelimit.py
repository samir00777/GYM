"""Counts how often something happens and says when it is too often.

The counters live in the shared cache, so they hold for every process of the site.
"""

import math
from datetime import timedelta
from hashlib import sha256

from django.core.cache import cache
from django.db import transaction
from django.shortcuts import render
from django.utils import timezone

from .utils import address_key


def _name(scope: str, key) -> str:
    # Hashed, because keys are email addresses, phone numbers and IP addresses.
    return f"limit:{scope}:{sha256(str(key).lower().encode()).hexdigest()[:32]}"


def hit(scope: str, key, limit: int, seconds: int) -> int:
    """Count one event. Returns how many there were since the window opened.

    From the limit on, is_blocked() is true until the window of that many seconds ends.
    """
    name, now = _name(scope, key), timezone.now()
    # One at a time, so two requests at once are counted as two.
    with transaction.atomic():
        count, end, _ = cache.get(name) or (0, now, limit)
        if end <= now:
            count, end = 0, now + timedelta(seconds=seconds)
        cache.set(name, (count + 1, end, limit), math.ceil((end - now).total_seconds()))
    return count + 1


def is_blocked(scope: str, key) -> int:
    """Seconds until this is allowed again. 0 means it is allowed now."""
    entry = cache.get(_name(scope, key))
    if not entry or entry[0] < entry[2]:
        return 0
    return max(0, math.ceil((entry[1] - timezone.now()).total_seconds()))


def block(scope: str, key, seconds: int) -> None:
    """Refuse this for so many seconds, whatever was counted before."""
    end = timezone.now() + timedelta(seconds=seconds)
    cache.set(_name(scope, key), (1, end, 1), seconds)


def clear(scope: str, key) -> None:
    cache.delete(_name(scope, key))


def wait_text(seconds: int) -> str:
    minutes = math.ceil(seconds / 60)
    if minutes >= 90:
        return f"{math.ceil(minutes / 60)} hours"
    return f"{minutes} minute{'' if minutes == 1 else 's'}"


def visitor_key(request) -> str:
    """The account of a logged-in person, the address of everybody else."""
    if request.user.is_authenticated:
        return f"user:{request.user.pk}"
    return f"address:{address_key(request)}"


def too_many_requests(request, seconds: int):
    """The friendly page with status 429."""
    context = {"wait": wait_text(seconds)}
    response = render(request, "429.html", context, status=429)
    response["Retry-After"] = str(seconds)
    return response
