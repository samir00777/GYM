from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .services import (
    ASK_PASSWORD,
    LAST_SEEN,
    TWO_STEP_DONE,
    needs_two_factor,
    safe_next,
    with_next,
)

# Pages that ask by themselves again and again. They say nothing about the person.
POLLS = {"notifications:bell", "attendance:crowd", "attendance:kiosk_ping"}
# Open without the second step, or the person could never do it.
OPEN = POLLS | {
    "accounts:logout",
    "accounts:logout_all",
    "accounts:two_factor_setup",
    "accounts:two_factor_verify",
    "accounts:confirm_password",
    "accounts:still_here",
    "core:healthcheck",
    "core:manifest",
    "core:service_worker",
    "core:offline",
    "core:robots",
    "set_language",
}


class StaffSessionMiddleware:
    """Two rules for people who see data of members.

    Managers and admins connect an authenticator app before they open anything. And
    after 30 quiet minutes a page with sensitive = True asks for the password again.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if settings.SESSION_COOKIE_NAME not in request.COOKIES:
            return None
        user, session = request.user, request.session
        if not user.is_authenticated or not (user.is_staff_role() or user.is_staff):
            return None
        name = request.resolver_match.view_name or ""
        if name not in POLLS:
            self.note_visit(session)
        if name in OPEN:
            return None
        if needs_two_factor(user) and not session.get(TWO_STEP_DONE):
            return self.send_to(request, "accounts:two_factor_setup")
        view = getattr(view_func, "view_class", None)
        sensitive = name.startswith("admin:") or getattr(view, "sensitive", False)
        if sensitive and session.get(ASK_PASSWORD):
            return self.send_to(request, "accounts:confirm_password")
        return None

    @staticmethod
    def note_visit(session):
        now = int(timezone.now().timestamp())
        quiet = now - session.get(LAST_SEEN, now)
        if quiet > settings.STAFF_IDLE_MINUTES * 60:
            session[ASK_PASSWORD] = True
        if quiet >= 60 or LAST_SEEN not in session:
            session[LAST_SEEN] = now

    @staticmethod
    def send_to(request, name):
        is_part = bool(request.headers.get("HX-Request"))
        if request.method == "GET" and not is_part:
            back = request.get_full_path()
        else:
            back = safe_next(request, request.headers.get("Referer", ""))
        url = with_next(reverse(name), back)
        if is_part:
            return HttpResponse(headers={"HX-Redirect": url})
        if request.method != "GET":
            messages.info(request, "Your last step was not saved. Please do it again.")
        return redirect(url)
