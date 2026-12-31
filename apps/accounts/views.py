import base64
from functools import partial

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth import logout
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetView,
)
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.views.generic import (
    CreateView,
    FormView,
    ListView,
    RedirectView,
    UpdateView,
    View,
)

from apps.core.legal import Purpose, record_consent
from apps.core.mixins import ManagerRequiredMixin, RateLimitMixin
from apps.core.utils import address_key

from .forms import (
    AcceptInviteForm,
    ConfirmPasswordForm,
    GainzPasswordResetForm,
    LoginCodeForm,
    LoginForm,
    ProfileForm,
    SignUpForm,
    StaffInviteForm,
    StaffStateForm,
    TwoFactorForm,
)
from .models import EmailVerificationToken, StaffInvite, TwoFactorDevice, User
from .services import (
    ASK_PASSWORD,
    TWO_STEP_DONE,
    can_use_two_factor,
    check_two_step,
    end_all_sessions,
    find_invite,
    finish_login,
    may_change,
    needs_two_factor,
    new_recovery_codes,
    pending_login,
    remember_language,
    roles_to_give,
    safe_next,
    send_invite,
    send_verification_email,
    send_welcome,
    set_role,
    start_login,
    turn_off_two_factor,
    turn_on_two_factor,
    two_factor_device,
    visible_staff,
    with_next,
)

DASHBOARDS = {
    User.Role.MEMBER: "members:dashboard",
    User.Role.TRAINER: "trainers:dashboard",
    User.Role.FRONT_DESK: "administration:dashboard",
    User.Role.BRANCH_MANAGER: "administration:dashboard",
    User.Role.ADMIN: "administration:dashboard",
}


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
        purposes = [Purpose.TERMS, Purpose.PRIVACY]
        if form.cleaned_data["offers"]:
            purposes.append(Purpose.OFFERS_EMAIL)
        for purpose in purposes:
            record_consent(purpose, source="sign-up", request=self.request, user=user)
        link = send_verification_email(user, self.request, safe_next(self.request))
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
        return start_login(self.request, form.get_user(), self.get_redirect_url())

    def get_success_url(self):
        return self.get_redirect_url() or reverse("accounts:dashboard")


class LoginCodeView(RateLimitMixin, FormView):
    """Six digits by email instead of the password."""

    rate_scope, rate_limit, rate_seconds = "login-code-page", 100, 15 * 60
    form_class = LoginCodeForm
    template_name = "accounts/login_code.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("accounts:dashboard")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        with_code = self.request.POST.get("step") == "code"
        return {**super().get_form_kwargs(), "with_code": with_code}

    def form_valid(self, form):
        if form.user:
            return start_login(self.request, form.user, safe_next(self.request))
        email = form.cleaned_data["email"]
        form = LoginCodeForm(initial={"email": email}, with_code=True)
        return self.render_to_response(self.get_context_data(form=form, email=email))


class TwoFactorVerifyView(FormView):
    """The second step of the login."""

    form_class = TwoFactorForm
    template_name = "accounts/two_factor_verify.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.account, self.next_url = request.user, safe_next(request)
            if request.session.get(TWO_STEP_DONE) or not two_factor_device(
                self.account
            ):
                return redirect("accounts:dashboard")
        else:
            self.account, self.next_url = pending_login(request)
            if self.account is None:
                messages.info(request, "That took too long. Please log in again.")
                return redirect("accounts:login")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "check": partial(check_two_step, self.request, self.account),
            "recovery": "recovery" in self.request.GET,
            "autofocus": True,
        }

    def form_valid(self, form):
        if self.request.user.is_authenticated:
            self.request.session[TWO_STEP_DONE] = True
            return redirect(self.next_url or "accounts:dashboard")
        return finish_login(self.request, self.account, self.next_url, two_step=True)


class TwoFactorMixin(LoginRequiredMixin):
    """For people who work here, after their second step."""

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if user.is_authenticated:
            if not can_use_two_factor(user):
                raise PermissionDenied("Two-step login is for the team.")
            self.device = two_factor_device(user)
            if self.device and not request.session.get(TWO_STEP_DONE):
                url = reverse("accounts:two_factor_verify")
                return redirect(with_next(url, safe_next(request)))
        return super().dispatch(request, *args, **kwargs)

    def check(self, code):
        check_two_step(self.request, self.request.user, code)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "check": self.check}

    def show_codes(self):
        """Ten new recovery codes. Only this answer has them."""
        response = render(
            self.request,
            "accounts/recovery_codes.html",
            {
                "codes": new_recovery_codes(self.request.user),
                "next": safe_next(self.request),
            },
        )
        response["Cache-Control"] = "private, no-store"
        return response


class TwoFactorSetupView(TwoFactorMixin, FormView):
    """Connects an authenticator app, or removes it with a last code."""

    form_class = TwoFactorForm
    template_name = "accounts/two_factor_setup.html"

    @cached_property
    def new_device(self):
        return TwoFactorDevice.objects.get_or_create(user=self.request.user)[0]

    def check(self, code):
        if self.device:
            return super().check(code)
        return turn_on_two_factor(self.request, self.new_device, code)

    def get_context_data(self, **kwargs):
        from apps.members.services import generate_qr_svg

        user = self.request.user
        context = {
            "is_required": needs_two_factor(user),
            "next": safe_next(self.request),
        }
        if self.device:
            context["codes_left"] = user.recovery_codes.filter(used_at=None).count()
        else:
            svg = generate_qr_svg(self.new_device.address())
            context["picture"] = base64.b64encode(svg.encode()).decode()
            key = self.new_device.key()
            context["key"] = " ".join(key[i : i + 4] for i in range(0, len(key), 4))
        return super().get_context_data(device=self.device, **context, **kwargs)

    def render_to_response(self, context, **kwargs):
        response = super().render_to_response(context, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def form_valid(self, form):
        if self.device is None:
            return self.show_codes()
        turn_off_two_factor(self.request.user)
        del self.request.session[TWO_STEP_DONE]
        if needs_two_factor(self.request.user):
            messages.info(self.request, "Now connect the new phone.")
            return redirect("accounts:two_factor_setup")
        messages.success(self.request, "Two-step login is off.")
        return redirect("accounts:profile")


class RecoveryCodesView(TwoFactorMixin, FormView):
    """New recovery codes, against a code of the app."""

    form_class = TwoFactorForm
    template_name = "accounts/recovery_codes.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and two_factor_device(request.user) is None:
            return redirect("accounts:two_factor_setup")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        return self.show_codes()


class ConfirmPasswordView(LoginRequiredMixin, FormView):
    """After 30 quiet minutes, before a page with sensitive data."""

    form_class = ConfirmPasswordForm
    template_name = "accounts/confirm_password.html"

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "user": self.request.user,
            "address": address_key(self.request),
        }

    def form_valid(self, form):
        self.request.session.pop(ASK_PASSWORD, None)
        return redirect(safe_next(self.request) or "accounts:dashboard")


class StillHereView(LoginRequiredMixin, View):
    """main.js calls this while somebody types, so a long text is not lost."""

    http_method_names = ["get"]

    def get(self, request):
        return HttpResponse(status=204)


class LogoutEverywhereView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request):
        end_all_sessions(request.user)
        logout(request)
        messages.success(request, "You are logged out on all devices.")
        return redirect("accounts:login")


class GainzLogoutView(LogoutView):
    http_method_names = ["post", "options"]


class AdminLoginView(GainzLoginView):
    """The sign-in page of the admin panel: same form, limits and second step.

    Somebody who is logged in with another account, for example as a member, sees which
    one it is and can sign in as an administrator here.
    """

    template_name = "custom_admin/login.html"

    def dispatch(self, request, *args, **kwargs):
        self.is_wrong_account = (
            request.user.is_authenticated and not admin.site.has_permission(request)
        )
        # Sending this person on to the panel would only lead back to this page.
        self.redirect_authenticated_user = not self.is_wrong_account
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        page = super().get(request, *args, **kwargs)
        page.status_code = 403 if self.is_wrong_account else 200
        return page

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            is_wrong_account=self.is_wrong_account, **kwargs
        )

    def form_valid(self, form):
        if self.is_wrong_account:  # The second step asks for nobody to be logged in.
            logout(self.request)
        return super().form_valid(form)

    def get_redirect_url(self):
        return super().get_redirect_url() or reverse("admin:index")


class GainzPasswordResetView(RateLimitMixin, PasswordResetView):
    rate_scope, rate_limit = "password-reset", 10
    form_class = GainzPasswordResetForm


class VerifyEmailView(View):
    def get(self, request, token):
        login_url = with_next(reverse("accounts:login"), safe_next(request))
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
            return redirect(login_url)
        record.used = True
        record.save(update_fields=["used", "updated_at"])
        record.user.is_email_verified = True
        record.user.save(update_fields=["is_email_verified"])
        send_welcome(record.user)
        messages.success(request, "Your email is confirmed. You can log in now.")
        return redirect(login_url)


class ProfileUpdateView(LoginRequiredMixin, UpdateView):
    template_name = "accounts/profile.html"
    form_class = ProfileForm
    success_url = reverse_lazy("accounts:profile")

    def get_object(self, queryset=None):
        # A fresh copy, so a rejected form does not change the name shown in the navbar.
        return User.objects.get(pk=self.request.user.pk)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            logins=self.request.user.logins.all()[:8],
            has_two_step=two_factor_device(self.request.user) is not None,
            **kwargs,
        )

    def form_valid(self, form):
        messages.success(self.request, "Your details are saved.")
        return remember_language(super().form_valid(form), self.object)


class DashboardRedirectView(LoginRequiredMixin, RedirectView):
    def get_redirect_url(self, *args, **kwargs):
        return reverse(DASHBOARDS[self.request.user.role])


class StaffListView(ManagerRequiredMixin, ListView):
    """Who works here, with their role, branch and two-step login."""

    template_name = "accounts/staff_list.html"
    context_object_name = "people"

    def get_queryset(self):
        return visible_staff(self.request.user).order_by(
            "-is_active", "home_branch__name", "first_name", "email"
        )

    def get_context_data(self, **kwargs):
        user = self.request.user
        context = super().get_context_data(**kwargs)
        for person in context["people"]:
            device = getattr(person, "two_factor", None)
            person.has_two_step = bool(device and device.confirmed_at)
            if may_change(user, person):
                person.form = StaffStateForm(
                    user=user,
                    initial={"role": person.role, "branch": person.home_branch_id},
                    auto_id=f"id_{person.pk}_%s",
                )
        invites = StaffInvite.objects.filter(accepted_at=None).select_related("branch")
        if user.role != User.Role.ADMIN:
            invites = invites.filter(
                branch=user.home_branch_id or 0, role__in=roles_to_give(user)
            )
        return {**context, "invites": invites}


class StaffInviteView(ManagerRequiredMixin, CreateView):
    """Sends a link. Nobody types a password for another person."""

    form_class = StaffInviteForm
    template_name = "accounts/staff_invite.html"
    success_url = reverse_lazy("accounts:staff")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def form_valid(self, form):
        link = send_invite(form.save(commit=False), self.request)
        if settings.DEBUG:
            messages.info(self.request, f"Development mode, the link is {link}")
        messages.success(
            self.request, f"The invitation is on its way to {form.instance.email}."
        )
        return redirect(self.success_url)


class StaffStateView(ManagerRequiredMixin, View):
    """Changes a role, stops the access or removes a lost phone."""

    http_method_names = ["post"]

    def post(self, request, pk):
        person = get_object_or_404(visible_staff(request.user), pk=pk)
        if not may_change(request.user, person):
            raise PermissionDenied("You cannot change this account.")
        action = request.POST.get("action")
        if action in ("stop", "allow"):
            person.is_active = action == "allow"
            person.save(update_fields=["is_active"])
            end_all_sessions(person)
            text = "can log in again" if person.is_active else "cannot log in any more"
        elif action == "reset":
            turn_off_two_factor(person)
            end_all_sessions(person)
            text = "can connect a new phone at the next login"
        else:
            form = StaffStateForm(request.POST, user=request.user)
            if not form.is_valid():
                messages.error(request, " ".join(sum(form.errors.values(), [])))
                return redirect("accounts:staff")
            if form.cleaned_data["role"] != person.role:
                set_role(person, form.cleaned_data["role"], request.user)
            if "branch" in form.fields:
                person.home_branch = form.cleaned_data["branch"]
            person.save()
            text = f"now works as {person.get_role_display().lower()}"
        messages.success(request, f"{person} {text}.")
        return redirect("accounts:staff")


class InviteCancelView(ManagerRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        invites = StaffInvite.objects.filter(accepted_at=None)
        if request.user.role != User.Role.ADMIN:
            invites = invites.filter(
                branch=request.user.home_branch_id or 0,
                role__in=roles_to_give(request.user),
            )
        get_object_or_404(invites, pk=pk).delete()
        messages.success(request, "The invitation does not work any more.")
        return redirect("accounts:staff")


class AcceptInviteView(RateLimitMixin, FormView):
    """The new colleague chooses a password and is logged in."""

    rate_scope, rate_limit = "invite", 30
    form_class = AcceptInviteForm
    template_name = "accounts/accept_invite.html"

    @cached_property
    def invite(self):
        return find_invite(self.kwargs["token"])

    def get(self, request, *args, **kwargs):
        if self.invite is None:
            return self.too_late()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if self.invite is None:
            return self.too_late()
        return super().post(request, *args, **kwargs)

    def too_late(self):
        return render(self.request, "accounts/invite_over.html", status=410)

    def get_form_kwargs(self):
        invite = self.invite
        user = User(
            email=invite.email, home_branch=invite.branch, is_email_verified=True
        )
        set_role(user, invite.role, invite.invited_by)
        return {**super().get_form_kwargs(), "user": user}

    def get_context_data(self, **kwargs):
        return super().get_context_data(invite=self.invite, **kwargs)

    def form_valid(self, form):
        with transaction.atomic():
            if not self.invite.accept():
                return self.too_late()
            user = form.save()
        return finish_login(self.request, user)
