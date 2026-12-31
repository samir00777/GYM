"""Which account of this site belongs to a person who comes from Google."""

from django.db import transaction

from apps.accounts.models import User
from apps.accounts.services import _tell_owner, end_all_sessions, send_welcome

from .google import GoogleError, Person
from .models import GoogleAccount

CLOSED = "This account is closed. Please ask the front desk."


def find_user(person: Person) -> User | None:
    """The account to log in, or None for somebody new.

    The first time, an account with the same email is connected. That is safe only when
    Google runs the mailbox. Otherwise the owner logs in the old way first.
    """
    known = (
        GoogleAccount.objects.select_related("user")
        .filter(google_id=person.google_id)
        .first()
    )
    user = known.user if known else User.objects.filter(email__iexact=person.email).first()
    if user is None:
        return None
    if not user.is_active:
        raise GoogleError(CLOSED)
    if known:
        return user
    if not person.owns_email:
        raise GoogleError(
            "This email already has an account. Log in with your password or an email "
            "code, then connect Google in your account settings."
        )
    if not user.is_email_verified:
        _take_over_unconfirmed(user)
    connect(user, person)
    return user


def _take_over_unconfirmed(user: User) -> None:
    """Nobody has proved this address before, so its password may be of a stranger."""
    user.set_unusable_password()
    user.is_email_verified = True
    user.save(update_fields=["password", "is_email_verified"])
    end_all_sessions(user)
    send_welcome(user)


@transaction.atomic
def connect(user: User, person: Person) -> GoogleAccount:
    other = GoogleAccount.objects.filter(google_id=person.google_id).first()
    if other and other.user_id != user.pk:
        raise GoogleError("This Google account already belongs to another account here.")
    mine = GoogleAccount.objects.filter(user=user).first()
    if mine and mine.google_id != person.google_id:
        raise GoogleError(
            "Your account uses another Google account. Disconnect that one first."
        )
    if mine:
        return mine
    account = GoogleAccount.objects.create(
        user=user, google_id=person.google_id, email=person.email
    )
    _tell_owner(
        user,
        "Google login is on",
        f"The Google account {person.email} can now open your account. If you did not "
        "do this, disconnect it in your account settings and change your password.",
    )
    return account
