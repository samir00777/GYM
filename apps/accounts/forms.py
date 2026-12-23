from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.utils import timezone

from apps.core.ratelimit import wait_text
from apps.core.utils import (
    address_key,
    clean_indian_phone,
    delete_file_later,
    validate_image,
)

User = get_user_model()


def split_name(name: str) -> tuple[str, str]:
    first, _, last = name.strip().partition(" ")
    return first, last.strip()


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
    referral_code = forms.CharField(required=False, max_length=12)

    field_order = ["name", "email", "phone", "password1", "password2", "referral_code"]

    class Meta:
        model = User
        fields = ["email"]
        widgets = {"email": forms.EmailInput(attrs={"autocomplete": "email"})}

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
        return born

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
