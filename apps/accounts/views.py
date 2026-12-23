from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetView,
    redirect_to_login,
)
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, RedirectView, UpdateView, View

from apps.core.mixins import RateLimitMixin

from .forms import GainzPasswordResetForm, LoginForm, ProfileForm, SignUpForm
from .models import EmailVerificationToken, User
from .services import send_verification_email

DASHBOARDS = {
    User.Role.MEMBER: "members:dashboard",
    User.Role.TRAINER: "trainers:dashboard",
    User.Role.FRONT_DESK: "administration:dashboard",
    User.Role.BRANCH_MANAGER: "administration:dashboard",
    User.Role.ADMIN: "administration:dashboard",
}


def remember_language(response, user):
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        user.preferred_language,
        max_age=31536000,
        samesite="Lax",
    )
    return response


class SignUpView(RateLimitMixin, CreateView):
    rate_scope, rate_limit = "signup", 30
    template_name = "accounts/signup.html"
    form_class = SignUpForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("accounts:dashboard")
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        return {"referral_code": self.request.GET.get("ref", "")}

    def form_valid(self, form):
        user = form.save()
        link = send_verification_email(user, self.request)
        return render(
            self.request,
            "accounts/signup_done.html",
            {"email": user.email, "debug_link": link if settings.DEBUG else ""},
        )


class GainzLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        return remember_language(super().form_valid(form), form.get_user())

    def get_success_url(self):
        return self.get_redirect_url() or reverse("accounts:dashboard")


class GainzLogoutView(LogoutView):
    http_method_names = ["post", "options"]


class AdminLoginView(View):
    """/admin/ uses the login page of the site, with the same limits."""

    def get(self, request):
        if request.user.is_authenticated:
            raise PermissionDenied("Only administrators can open the data admin.")
        return redirect_to_login(request.GET.get("next") or reverse("admin:index"))


class GainzPasswordResetView(RateLimitMixin, PasswordResetView):
    rate_scope, rate_limit = "password-reset", 10
    form_class = GainzPasswordResetForm


class VerifyEmailView(View):
    def get(self, request, token):
        record = (
            EmailVerificationToken.objects.select_related("user")
            .filter(token=token)
            .first()
        )
        if record is None or record.used or record.is_expired():
            if record and record.user.is_email_verified:
                messages.info(
                    request, "Your email is already confirmed. You can log in."
                )
            else:
                messages.error(
                    request, "This link is not valid any more. Log in to get a new one."
                )
            return redirect("accounts:login")
        record.used = True
        record.save(update_fields=["used", "updated_at"])
        record.user.is_email_verified = True
        record.user.save(update_fields=["is_email_verified"])
        messages.success(request, "Your email is confirmed. You can log in now.")
        return redirect("accounts:login")


class ProfileUpdateView(LoginRequiredMixin, UpdateView):
    template_name = "accounts/profile.html"
    form_class = ProfileForm
    success_url = reverse_lazy("accounts:profile")

    def get_object(self, queryset=None):
        # A fresh copy, so a rejected form does not change the name shown in the navbar.
        return User.objects.get(pk=self.request.user.pk)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            logins=self.request.user.logins.all()[:8], **kwargs
        )

    def form_valid(self, form):
        messages.success(self.request, "Your details are saved.")
        return remember_language(super().form_valid(form), self.object)


class DashboardRedirectView(LoginRequiredMixin, RedirectView):
    def get_redirect_url(self, *args, **kwargs):
        return reverse(DASHBOARDS[self.request.user.role])
