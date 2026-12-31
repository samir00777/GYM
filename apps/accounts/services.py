import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import login, update_session_auth_hash
from django.core.exceptions import ValidationError
from django.db.models import F
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme

from apps.core import ratelimit
from apps.core.legal import changed_documents
from apps.core.models import SiteSetting
from apps.core.utils import client_ip, send_templated_email

from .models import (
    EmailVerificationToken,
    LoginActivity,
    LoginCode,
    RecoveryCode,
    StaffInvite,
    TwoFactorDevice,
    User,
    hash_code,
)

DAY = 24 * 3600
# Wrong tries for one account, and how long it then waits.
LOGIN_WAITS = ((10, 15 * 60), (5, 60))
WARN_OWNER_AT = 20
# High, because everybody on the Wi-Fi of a gym shares one address.
ADDRESS_TRIES, ADDRESS_WINDOW = 100, 15 * 60


def login_is_blocked(email: str, address: str) -> int:
    """Seconds until this account or this address may try again, 0 when it may now.

    Accounts that do not exist behave the same, so nobody can find out which ones do.
    """
    return max(
        ratelimit.is_blocked("login-wait", email),
        ratelimit.is_blocked("login-address", address),
    )


def record_login_failure(email: str, address: str) -> None:
    """Count a wrong password for the account and for the address, each on its own."""
    ratelimit.hit("login-address", address, ADDRESS_TRIES, ADDRESS_WINDOW)
    tries = ratelimit.hit("login-tries", email, WARN_OWNER_AT, DAY)
    for limit, seconds in LOGIN_WAITS:
        if tries >= limit:
            ratelimit.block("login-wait", email, seconds)
            break
    if tries == WARN_OWNER_AT:
        owner = User.objects.filter(email__iexact=email, is_active=True).first()
        if owner:
            send_templated_email(
                "Many wrong passwords for your account",
                "login_warning",
                {"user": owner, "tries": tries},
                owner.email,
                user=owner,
            )


def clear_login_failures(email: str) -> None:
    """After the right password the account starts from zero."""
    ratelimit.clear("login-tries", email)
    ratelimit.clear("login-wait", email)


def send_verification_email(user: User, request, next_url: str = "") -> str:
    """Email a fresh confirmation link and return it."""
    token = EmailVerificationToken.objects.create(user=user)
    link = request.build_absolute_uri(
        with_next(reverse("accounts:verify_email", args=[token.token]), next_url)
    )
    send_templated_email(
        "Confirm your email",
        "verify_email",
        {"user": user, "link": link},
        user.email,
        user=user,
    )
    return link


def resend_verification_email(user: User, request) -> None:
    """Send the link again, at most once every two minutes."""
    recent = timezone.now() - timedelta(minutes=2)
    if not user.email_tokens.filter(created_at__gte=recent).exists():
        send_verification_email(user, request, safe_next(request))


def send_welcome(user: User) -> None:
    """Once for each member, when we know that the address is theirs."""
    if user.is_member() and user.is_email_verified:
        send_templated_email(
            f"Welcome to {SiteSetting.load().gym_name}",
            "welcome",
            {"user": user, "site": settings.SITE_URL.rstrip("/")},
            user.email,
            user=user,
            dedupe_key=f"welcome:{user.pk}",
        )


# Where to go after the login


def safe_next(request, url: str = "") -> str:
    """The page the visitor came from, or "" when it is on another site."""
    url = url or request.POST.get("next") or request.GET.get("next") or ""
    is_ours = url_has_allowed_host_and_scheme(
        url, {request.get_host()}, require_https=request.is_secure()
    )
    return url if is_ours else ""


def with_next(address: str, next_url: str) -> str:
    return f"{address}?{urlencode({'next': next_url})}" if next_url else address


# Logging in

BACKEND = "django.contrib.auth.backends.ModelBackend"
# Names in the session
PENDING, TWO_STEP_DONE = "two_step_pending", "two_step_done"
LAST_SEEN, ASK_PASSWORD = "last_seen", "ask_password"
PENDING_SECONDS = 10 * 60


def login_details(request) -> dict:
    if request is None:
        return {}
    return {
        "ip_address": client_ip(request),
        "user_agent": request.META.get("HTTP_USER_AGENT", "")[:300],
    }


def remember_language(response, user):
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        user.preferred_language,
        max_age=31536000,
        samesite="Lax",
    )
    return response


def start_login(request, user, next_url: str = ""):
    """After the right password or email code: log in, or ask for the second step."""
    if two_factor_device(user) is None:
        return finish_login(request, user, next_url)
    request.session[PENDING] = {
        "user": user.pk,
        "hash": user.get_session_auth_hash(),
        "at": int(timezone.now().timestamp()),
        "next": next_url,
    }
    return redirect("accounts:two_factor_verify")


def pending_login(request) -> tuple[User | None, str]:
    """Who still has to type the code of the app, and where they want to go."""
    data = request.session.get(PENDING) or {}
    age = timezone.now().timestamp() - data.get("at", 0)
    user = User.objects.filter(pk=data.get("user"), is_active=True).first()
    if (
        user is None
        or age > PENDING_SECONDS
        or not constant_time_compare(data["hash"], user.get_session_auth_hash())
    ):
        return None, ""
    return user, data["next"]


def finish_login(request, user, next_url: str = "", *, two_step=False):
    request.session.pop(PENDING, None)
    login(request, user, backend=BACKEND)
    if two_step:
        request.session[TWO_STEP_DONE] = True
    if changed_documents(user):
        next_url = with_next(reverse("core:legal_update"), next_url)
    return remember_language(redirect(next_url or "accounts:dashboard"), user)


def end_all_sessions(user, request=None) -> None:
    """Log out every device. With a request, the one in use stays logged in."""
    User.objects.filter(pk=user.pk).update(session_version=F("session_version") + 1)
    user.refresh_from_db(fields=["session_version"])
    if user.is_member():
        # The check-in code on a lost phone stops working too.
        from apps.members.models import MemberProfile

        MemberProfile.objects.filter(user=user).update(
            code_version=F("code_version") + 1
        )
    if request is not None:
        update_session_auth_hash(request, user)


def _tell_owner(user, subject: str, text: str) -> None:
    """A warning by email, because the owner may not be the one who did it."""
    send_templated_email(
        subject, "account_change", {"user": user, "text": text}, user.email, user=user
    )


# Login by a code in an email

CODE_MAILS, CODE_TRIES = 5, 20


def send_login_code(email: str) -> None:
    """Email six digits. An unknown address gives the same answers as a known one."""
    wait = ratelimit.is_blocked("login-code", email)
    if wait:
        raise ValidationError(
            f"Too many codes. Wait {ratelimit.wait_text(wait)}, or use your password."
        )
    ratelimit.hit("login-code", email, CODE_MAILS, 3600)
    user = User.objects.filter(email__iexact=email, is_active=True).first()
    if user is None:
        return
    user.login_codes.all().delete()
    code = f"{secrets.randbelow(10**6):06d}"
    LoginCode.objects.create(
        user=user,
        code_hash=LoginCode.hash(user, code),
        expires_at=timezone.now() + LoginCode.LIFETIME,
    )
    send_templated_email(
        "Your login code",
        "login_code",
        {"user": user, "code": code},
        user.email,
        user=user,
    )


def check_login_code(email: str, code: str) -> User:
    """The person who got this code. Raises for a wrong or old one."""
    wait = ratelimit.is_blocked("login-code-tries", email)
    if wait:
        raise ValidationError(
            f"Too many wrong codes. Wait {ratelimit.wait_text(wait)}, or use your "
            "password."
        )
    found = (
        LoginCode.objects.filter(user__email__iexact=email, user__is_active=True)
        .select_related("user")
        .first()
    )
    if found is None or not found.check_code(code):
        ratelimit.hit("login-code-tries", email, CODE_TRIES, DAY)
        raise ValidationError("This code is wrong or older than 10 minutes.")
    ratelimit.clear("login-code-tries", email)
    user = found.user
    if not user.is_email_verified:  # The code came to this address.
        user.is_email_verified = True
        user.save(update_fields=["is_email_verified"])
        send_welcome(user)
    return user


# Two-step login

TWO_STEP_ROLES = (User.Role.BRANCH_MANAGER, User.Role.ADMIN)
TWO_STEP_TRIES, TWO_STEP_WAIT = 5, 15 * 60
# Without letters and digits that look alike.
CODE_LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def can_use_two_factor(user) -> bool:
    return not user.is_member() or user.is_staff


def needs_two_factor(user) -> bool:
    """Managers and admins must use it: they see health and payment data."""
    return settings.TWO_FACTOR_REQUIRED and (
        user.role in TWO_STEP_ROLES or user.is_superuser
    )


def two_factor_device(user) -> TwoFactorDevice | None:
    return TwoFactorDevice.objects.filter(user=user, confirmed_at__isnull=False).first()


def _count_two_step(request, user, check) -> None:
    """Run a check of a code, at most five wrong ones in a quarter of an hour."""
    wait = ratelimit.is_blocked("two-step", user.pk)
    if wait:
        raise ValidationError(
            f"Too many wrong codes. Wait {ratelimit.wait_text(wait)} and try again."
        )
    if check():
        ratelimit.clear("two-step", user.pk)
        return
    LoginActivity.objects.create(user=user, success=False, **login_details(request))
    if ratelimit.hit("two-step", user.pk, TWO_STEP_TRIES, TWO_STEP_WAIT) == (
        TWO_STEP_TRIES
    ):
        _tell_owner(
            user,
            "Somebody may know your password",
            "Somebody typed your password and then five wrong codes for the two-step "
            "login. Nobody got in with these codes. If it was not you, change your "
            "password now.",
        )
    raise ValidationError("This code is wrong, too old or already used.")


def check_two_step(request, user, code: str) -> None:
    """A code of the app or a recovery code. Raises when it is wrong."""
    device = two_factor_device(user)

    def check() -> bool:
        if len(code) == 6:
            return device is not None and device.verify(code)
        found = user.recovery_codes.filter(
            code_hash=hash_code(f"recovery:{user.pk}:{code}"), used_at=None
        ).first()
        if found is None or not found.use():
            return False
        left = user.recovery_codes.filter(used_at=None).count()
        _tell_owner(
            user,
            "A recovery code was used",
            f"Somebody used one of your recovery codes. {left} are left. If it was not "
            "you, change your password and make new codes now.",
        )
        return True

    _count_two_step(request, user, check)


def turn_on_two_factor(request, device: TwoFactorDevice, code: str) -> None:
    """The first right code connects the app. Other sessions of the account end."""
    user = device.user
    _count_two_step(request, user, lambda: device.confirm(code))
    end_all_sessions(user, request)
    request.session[TWO_STEP_DONE] = True
    _log_two_step(user, "on")
    _tell_owner(
        user,
        "Two-step login is on",
        "From now on your account asks for a code of your authenticator app. If you did "
        "not do this, tell your admin at once.",
    )


def turn_off_two_factor(user) -> None:
    TwoFactorDevice.objects.filter(user=user).delete()
    user.recovery_codes.all().delete()
    ratelimit.clear("two-step", user.pk)
    _log_two_step(user, "off")
    _tell_owner(
        user,
        "Two-step login is off",
        "The connection to your authenticator app was removed. If you did not ask for "
        "this, change your password and tell your admin at once.",
    )


def _log_two_step(user, state: str) -> None:
    from apps.administration.services import log_action

    log_action("UPDATE", "TwoFactorDevice", user.pk, {"two-step login": state})


def new_recovery_codes(user) -> list[str]:
    """Ten codes, shown once. The old ones stop working."""
    codes = ["".join(secrets.choice(CODE_LETTERS) for _ in range(10)) for _ in "x" * 10]
    user.recovery_codes.all().delete()
    RecoveryCode.objects.bulk_create(
        RecoveryCode(user=user, code_hash=hash_code(f"recovery:{user.pk}:{code}"))
        for code in codes
    )
    return [f"{code[:5]}-{code[5:]}" for code in codes]


# Staff accounts


def roles_to_give(user) -> tuple:
    """The roles this person may hand out: never a higher one than their own."""
    role = User.Role
    return {
        role.BRANCH_MANAGER: (role.FRONT_DESK, role.TRAINER),
        role.ADMIN: (role.TRAINER, role.FRONT_DESK, role.BRANCH_MANAGER, role.ADMIN),
    }.get(user.role, ())


def visible_staff(user):
    """Everybody who works here for an admin, the own branch for a manager."""
    staff = User.objects.exclude(role=User.Role.MEMBER)
    if user.role != User.Role.ADMIN:
        staff = staff.filter(home_branch=user.home_branch_id or 0)
    return staff.select_related("home_branch", "two_factor")


def may_change(user, person) -> bool:
    """Nobody changes the own account here, or one that has more rights."""
    return (
        user.pk != person.pk
        and person.role in roles_to_give(user)
        and (user.is_superuser or not person.is_superuser)
        and (
            user.role == User.Role.ADMIN or user.home_branch_id == person.home_branch_id
        )
    )


def send_invite(invite: StaffInvite, request) -> str:
    """Email the link. An older open invitation for the same address stops working."""
    token = secrets.token_urlsafe(32)
    StaffInvite.objects.filter(email__iexact=invite.email, accepted_at=None).delete()
    invite.token_hash = hash_code(f"invite:{token}")
    invite.expires_at = timezone.now() + StaffInvite.LIFETIME
    invite.save()
    link = request.build_absolute_uri(reverse("accounts:accept_invite", args=[token]))
    send_templated_email(
        "Your invitation to the team",
        "staff_invite",
        {"invite": invite, "link": link},
        invite.email,
        branch=invite.branch,
    )
    return link


def find_invite(token: str) -> StaffInvite | None:
    invite = (
        StaffInvite.objects.select_related("invited_by", "branch")
        .filter(token_hash=hash_code(f"invite:{token}"))
        .first()
    )
    return invite if invite and invite.is_valid() else None


def set_role(user, role: str, by) -> None:
    """Only a superuser makes another one, and a lower role loses the data admin."""
    user.role = role
    user.is_staff = user.is_superuser = role == User.Role.ADMIN and by.is_superuser
