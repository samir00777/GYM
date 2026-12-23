from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from apps.core.models import Branch
from apps.core.ratelimit import wait_text
from apps.core.utils import (
    address_key,
    clean_indian_phone,
    delete_file_later,
    validate_image,
)

from .models import StaffInvite, age_on

User = get_user_model()


def split_name(name: str) -> tuple[str, str]:
    first, _, last = name.strip().partition(" ")
    return first, last.strip()


def check_birthday(born, user=None):
    """Members are 12 or older, and nobody gets around the parent with a new birthday."""
    age = age_on(born, timezone.localdate()) if born else None
    if user is not None and user.is_minor() and (age is None or age >= 18):
        raise ValidationError(
            "Your account says that you are under 18. The front desk corrects a wrong "
            "date of birth."
        )
    if age is not None and not 12 <= age <= 110:
        raise ValidationError("Enter your real date of birth. Members are 12+.")
    return born


class SignUpForm(UserCreationForm):
    name = forms.CharField(
        label="Full name",
        max_length=120,
        widget=forms.TextInput(attrs={"autocomplete": "name", "autofocus": True}),
    )
    phone = forms.CharField(
        label="Mobile number",
        max_length=15,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    date_of_birth = forms.DateField(
        help_text="Under 18, a parent must agree. We ask for their name in the next step.",
        widget=forms.DateInput(
            attrs={"type": "date", "autocomplete": "bday"}, format="%Y-%m-%d"
        ),
    )
    referral_code = forms.CharField(required=False, max_length=12)
    terms = forms.BooleanField(
        error_messages={"required": "Please agree to the terms to create an account."}
    )
    offers = forms.BooleanField(
        required=False,
        label="Send me offers and news by email. I can stop this at any time.",
    )

    field_order = [
        "name",
        "email",
        "phone",
        "date_of_birth",
        "password1",
        "password2",
        "referral_code",
        "terms",
        "offers",
    ]

    class Meta:
        model = User
        fields = ["email"]
        widgets = {"email": forms.EmailInput(attrs={"autocomplete": "email"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["terms"].label = format_html(
            'I have read the <a href="{}" target="_blank">terms</a> and the '
            '<a href="{}" target="_blank">privacy notice</a> and agree to them.',
            reverse("core:legal", args=["terms"]),
            reverse("core:legal", args=["privacy"]),
        )

    def clean_date_of_birth(self):
        return check_birthday(self.cleaned_data["date_of_birth"])

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("This email already has an account. Log in instead.")
        return email

    def clean_phone(self):
        return clean_indian_phone(self.cleaned_data["phone"])

    def clean_referral_code(self):
        from apps.members.models import MemberProfile

        code = self.cleaned_data["referral_code"].strip().upper()
        if code and not MemberProfile.objects.filter(referral_code=code).exists():
            raise ValidationError(
                "We do not know this code. Check it, or leave it empty."
            )
        return code

    def save(self, commit=True):
        """Create a member account and remember who referred it."""
        user = super().save(commit=False)
        user.first_name, user.last_name = split_name(self.cleaned_data["name"])
        user.phone = self.cleaned_data["phone"]
        user.date_of_birth = self.cleaned_data["date_of_birth"]
        user.role = User.Role.MEMBER
        if commit:
            user.save()
            self.save_referral(user)
        return user

    def save_referral(self, user):
        from apps.billing.models import Referral
        from apps.members.models import MemberProfile

        code = self.cleaned_data.get("referral_code")
        referrer = (
            MemberProfile.objects.filter(referral_code=code).first() if code else None
        )
        if referrer:
            Referral.objects.create(referrer=referrer, referred=user.member_profile)


class LoginForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )

    def clean_username(self):
        return self.cleaned_data["username"].lower()

    def clean(self):
        from .services import login_is_blocked

        email = self.cleaned_data.get("username", "")
        wait = login_is_blocked(email, address_key(self.request))
        if wait:
            raise ValidationError(
                f"Too many wrong tries. Wait {wait_text(wait)} and try again."
            )
        return super().clean()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.role == User.Role.MEMBER and not user.is_email_verified:
            from .services import resend_verification_email

            resend_verification_email(user, self.request)
            raise ValidationError(
                "Confirm your email first. We have sent the link to your inbox again.",
                code="unverified",
            )


class LoginCodeForm(forms.Form):
    """First only the email. The next page shows the box for the code."""

    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True})
    )
    code = forms.CharField(
        label="Code from the email",
        max_length=12,
        required=False,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}
        ),
    )
    user = None

    def __init__(self, *args, with_code=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.with_code = with_code
        if with_code:
            self.fields["email"].widget = forms.HiddenInput()
            self.fields["code"].required = True
            self.fields["code"].widget.attrs["autofocus"] = True
        else:
            del self.fields["code"]

    def clean_email(self):
        return self.cleaned_data["email"].lower()

    def clean(self):
        from .services import check_login_code, send_login_code

        data = super().clean()
        if self.errors:
            return data
        if self.with_code:
            code = "".join(data["code"].split())
            self.user = check_login_code(data["email"], code)
        else:
            send_login_code(data["email"])
        return data


class TwoFactorForm(forms.Form):
    """Six digits of the app. check gets the code and raises when it is wrong."""

    code = forms.CharField(
        label="Code from your authenticator app",
        max_length=20,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}
        ),
    )

    def __init__(self, *args, check, recovery=False, autofocus=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.check = check
        # Not on the page with the instructions: it would scroll past them.
        self.fields["code"].widget.attrs["autofocus"] = autofocus
        if recovery:
            self.fields["code"].label = "Recovery code"
            self.fields["code"].help_text = (
                "Ten letters and digits. Each code works once."
            )
            self.fields["code"].widget.attrs.update(
                inputmode="text", autocomplete="off", autocapitalize="characters"
            )

    def clean_code(self):
        code = "".join(self.cleaned_data["code"].split()).replace("-", "").upper()
        self.check(code)
        return code


class ConfirmPasswordForm(forms.Form):
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "autofocus": True}
        ),
    )

    def __init__(self, *args, user, address, **kwargs):
        super().__init__(*args, **kwargs)
        self.user, self.address = user, address

    def clean_password(self):
        from . import services

        email = self.user.email
        wait = services.login_is_blocked(email, self.address)
        if wait:
            raise ValidationError(
                f"Too many wrong tries. Wait {wait_text(wait)} and try again."
            )
        if not self.user.check_password(self.cleaned_data["password"]):
            services.record_login_failure(email, self.address)
            raise ValidationError("This password is wrong.")
        services.clear_login_failures(email)
        return ""


class RoleFormMixin:
    """Offers only the roles and branches that this person may give."""

    def limit_to(self, user):
        from .services import roles_to_give

        self.fields["role"].choices = [
            (role.value, role.label) for role in roles_to_give(user)
        ]
        self.fields["branch"].empty_label = "Choose a branch"
        if user.role != User.Role.ADMIN:
            del self.fields["branch"]

    def check_branch(self, branch):
        if not branch and self.cleaned_data.get("role") not in (None, User.Role.ADMIN):
            self.add_error("branch", "Choose the branch where this person works.")


class StaffInviteForm(RoleFormMixin, forms.ModelForm):
    class Meta:
        model = StaffInvite
        fields = ["email", "role", "branch"]

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to(user)
        if "branch" not in self.fields:
            self.instance.branch = user.home_branch
        self.instance.invited_by = user

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(
                "This email already has an account. Use a work email for the team."
            )
        return email

    def clean(self):
        data = super().clean()
        if "branch" in self.fields:
            self.check_branch(data.get("branch"))
        elif self.instance.branch is None:
            raise ValidationError(
                "Your account has no branch. Ask an admin to set one."
            )
        return data


class StaffStateForm(RoleFormMixin, forms.Form):
    role = forms.ChoiceField()
    branch = forms.ModelChoiceField(Branch.objects.all(), required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to(user)

    def clean(self):
        data = super().clean()
        if "branch" in self.fields:
            self.check_branch(data.get("branch"))
        return data


class AcceptInviteForm(SetPasswordForm):
    """The new colleague types name and password. Nobody else knows the password."""

    name = forms.CharField(
        label="Full name",
        max_length=120,
        widget=forms.TextInput(attrs={"autocomplete": "name", "autofocus": True}),
    )
    phone = forms.CharField(
        label="Mobile number",
        max_length=15,
        required=False,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )

    field_order = ["name", "phone", "new_password1", "new_password2"]

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        return clean_indian_phone(phone) if phone else ""

    def save(self, commit=True):
        self.user.first_name, self.user.last_name = split_name(
            self.cleaned_data["name"]
        )
        self.user.phone = self.cleaned_data["phone"]
        return super().save(commit)


class ProfileForm(forms.ModelForm):
    name = forms.CharField(label="Full name", max_length=120)

    field_order = [
        "name",
        "phone",
        "avatar",
        "date_of_birth",
        "gender",
        "preferred_language",
    ]

    class Meta:
        model = User
        fields = ["phone", "avatar", "date_of_birth", "gender", "preferred_language"]
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel"}),
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
        labels = {"avatar": "Photo", "preferred_language": "Language"}
        help_texts = {"gender": "Needed to book women-only classes"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].initial = self.instance.get_full_name()
        self.old_avatar = self.instance.avatar.name

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        return clean_indian_phone(phone) if phone else ""

    def clean_avatar(self):
        avatar = self.cleaned_data["avatar"]
        # A new upload has a content_type; the stored file does not.
        return validate_image(avatar) if hasattr(avatar, "content_type") else avatar

    def clean_date_of_birth(self):
        born = self.cleaned_data["date_of_birth"]
        if born and born >= timezone.localdate():
            raise ValidationError("Enter a date in the past.")
        return (
            check_birthday(born, self.instance) if self.instance.is_member() else born
        )

    def save(self, commit=True):
        self.instance.first_name, self.instance.last_name = split_name(
            self.cleaned_data["name"]
        )
        user = super().save(commit)
        if commit and self.old_avatar != user.avatar.name:
            # The link to a photo somebody replaced or removed must stop working.
            delete_file_later(user.avatar.storage, self.old_avatar)
        return user


class GainzPasswordResetForm(PasswordResetForm):
    """Sends the link through the outbox, so a broken mail server is noticed."""

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        from apps.notifications.services import queue_message

        queue_message(
            "email",
            to_email,
            render_to_string(subject_template_name, context),
            render_to_string(email_template_name, context),
            html=render_to_string(html_email_template_name, context),
            user=context["user"],
            template_key="password_reset",
        )
