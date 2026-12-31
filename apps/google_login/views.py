import secrets

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.generic import FormView, View

from apps.accounts.models import User
from apps.accounts.services import safe_next, send_welcome, start_login
from apps.core.legal import Purpose, record_consent
from apps.core.mixins import RateLimitMixin

from . import google, services
from .forms import GoogleSignUpForm
from .models import GoogleAccount

# Names in the session
FLOW, NEW_PERSON = "google_login", "google_new_person"
MINUTES = 15


def now() -> int:
    return int(timezone.now().timestamp())


def is_fresh(data) -> bool:
    return bool(data) and now() - data["at"] < MINUTES * 60


class GoogleMixin:
    def dispatch(self, request, *args, **kwargs):
        if not google.is_ready():
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def redirect_uri(self) -> str:
        """Must be written in the Google Cloud Console in exactly the same way."""
        return self.request.build_absolute_uri(reverse("google_login:callback"))

    def give_up(self, text: str):
        messages.error(self.request, text)
        if self.request.user.is_authenticated:
            return redirect("accounts:profile")
        return redirect("accounts:login")


class StartView(RateLimitMixin, GoogleMixin, View):
    """The button. Only POST, so no other website can start a login here."""

    rate_scope, rate_limit, rate_seconds = "google-login", 100, 15 * 60
    http_method_names = ["post"]

    def post(self, request):
        flow = {
            "state": secrets.token_urlsafe(24),
            "nonce": secrets.token_urlsafe(24),
            "verifier": secrets.token_urlsafe(48),
            "next": safe_next(request),
            "user": request.user.pk,
            "at": now(),
        }
        request.session[FLOW] = flow
        return redirect(
            google.login_address(
                self.redirect_uri(), flow["state"], flow["nonce"], flow["verifier"]
            )
        )


class CallbackView(GoogleMixin, View):
    """Google sends the person back to this address."""

    http_method_names = ["get"]

    def get(self, request):
        flow = request.session.pop(FLOW, None)  # Each one works once.
        state = request.GET.get("state", "")
        if (
            not is_fresh(flow)
            or not constant_time_compare(flow["state"], state)
            or flow["user"] != request.user.pk
        ):
            return self.give_up("That took too long. Please try again.")
        code = request.GET.get("code")
        if not code:
            return self.give_up("The login with Google was cancelled.")
        try:
            person = google.fetch_person(
                code, self.redirect_uri(), flow["nonce"], flow["verifier"]
            )
            if request.user.is_authenticated:
                services.connect(request.user, person)
                messages.success(request, "You can now log in with Google.")
                return redirect("accounts:profile")
            with transaction.atomic():
                user = services.find_user(person)
        except google.GoogleError as error:
            return self.give_up(str(error))
        if user:
            return start_login(request, user, flow["next"])
        request.session[NEW_PERSON] = {
            "google_id": person.google_id,
            "email": person.email,
            "name": person.name,
            "next": flow["next"],
            "at": now(),
        }
        return redirect("google_login:finish")


class FinishView(RateLimitMixin, GoogleMixin, FormView):
    """The last questions for a new member."""

    rate_scope, rate_limit = "signup", 30
    template_name = "google_login/finish.html"
    form_class = GoogleSignUpForm

    def dispatch(self, request, *args, **kwargs):
        self.person = request.session.get(NEW_PERSON)
        if request.user.is_authenticated:
            return redirect("accounts:dashboard")
        if not is_fresh(self.person):
            request.session.pop(NEW_PERSON, None)
            messages.info(request, "Please press the Google button again.")
            return redirect("accounts:login")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "email": self.person["email"]}

    def get_initial(self):
        return {"name": self.person["name"]}

    def get_context_data(self, **kwargs):
        return super().get_context_data(email=self.person["email"], **kwargs)

    def form_valid(self, form):
        email, google_id = self.person["email"], self.person["google_id"]
        self.request.session.pop(NEW_PERSON)
        with transaction.atomic():
            if (
                User.objects.filter(email__iexact=email).exists()
                or GoogleAccount.objects.filter(google_id=google_id).exists()
            ):  # The form was sent twice, or an account was made in another tab.
                messages.info(self.request, "You have an account already. Log in.")
                return redirect("accounts:login")
            user = form.save()
            GoogleAccount.objects.create(user=user, google_id=google_id, email=email)
            purposes = [Purpose.TERMS, Purpose.PRIVACY]
            if form.cleaned_data["offers"]:
                purposes.append(Purpose.OFFERS_EMAIL)
            for purpose in purposes:
                record_consent(
                    purpose, source="sign-up", request=self.request, user=user
                )
            send_welcome(user)
        return start_login(self.request, user, self.person["next"])


class SetPasswordView(LoginRequiredMixin, FormView):
    """A first password for people who joined with Google."""

    template_name = "google_login/set_password.html"
    form_class = SetPasswordForm
    success_url = reverse_lazy("accounts:profile")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.has_usable_password():
            return redirect("accounts:password_change")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def form_valid(self, form):
        update_session_auth_hash(self.request, form.save())
        messages.success(self.request, "Your password is saved.")
        return super().form_valid(form)


class DisconnectView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request):
        if not request.user.has_usable_password():
            messages.info(request, "Choose a password first, or you could not log in.")
            return redirect("google_login:set_password")
        GoogleAccount.objects.filter(user=request.user).delete()
        messages.success(request, "Google can no longer open your account.")
        return redirect("accounts:profile")
