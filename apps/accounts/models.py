import secrets
from datetime import timedelta

import pyotp
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core.crypto import decrypt, encrypt
from apps.core.models import TimeStampedModel

from .managers import UserManager


def new_token():
    return secrets.token_urlsafe(32)


def new_secret():
    """The key of an authenticator app, encrypted for the database."""
    return encrypt(pyotp.random_base32())


def age_on(born, day) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def hash_code(text: str) -> str:
    """Codes and tokens are stored like this, so a copy of the database opens nothing."""
    return salted_hmac("accounts.code", text, algorithm="sha256").hexdigest()


# The sample data saves its pictures under names that start like this.
SAMPLE_PHOTO = "avatars/sample-"


class User(AbstractUser):
    """Logs in by email and has one role."""

    class Role(models.TextChoices):
        MEMBER = "MEMBER", "Member"
        TRAINER = "TRAINER", "Trainer"
        FRONT_DESK = "FRONT_DESK", "Front desk"
        BRANCH_MANAGER = "BRANCH_MANAGER", "Branch manager"
        ADMIN = "ADMIN", "Admin"

    class Gender(models.TextChoices):
        FEMALE = "F", "Female"
        MALE = "M", "Male"
        OTHER = "O", "Other"

    username = None
    email = models.EmailField("email address", unique=True)
    phone = models.CharField(max_length=15, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    avatar = models.ImageField(upload_to="avatars/", blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=1, choices=Gender.choices, blank=True)
    home_branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    preferred_language = models.CharField(
        max_length=2, choices=[("en", "English"), ("hi", "हिन्दी")], default="en"
    )
    is_email_verified = models.BooleanField(default=False)
    session_version = models.PositiveIntegerField(
        default=1, editable=False, help_text="A new number ends all sessions"
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        ordering = ["email"]

    def __str__(self):
        return self.get_full_name() or self.email

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def is_member(self):
        return self.role == self.Role.MEMBER

    def is_minor(self) -> bool:
        age = self.age()
        return age is not None and age < 18

    def is_trainer(self):
        return self.role == self.Role.TRAINER

    def has_sample_photo(self) -> bool:
        """The picture shows nobody who exists, so pages must say that it is an example."""
        return self.avatar.name.startswith(SAMPLE_PHOTO)

    def is_staff_role(self):
        return self.role in (
            self.Role.FRONT_DESK,
            self.Role.BRANCH_MANAGER,
            self.Role.ADMIN,
        )

    # Django compares this text with the one in the session on each request.

    def get_session_auth_hash(self):
        return f"{super().get_session_auth_hash()}.{self.session_version}"

    def get_session_auth_fallback_hash(self):
        for text in super().get_session_auth_fallback_hash():
            yield f"{text}.{self.session_version}"

    def age(self):
        if not self.date_of_birth:
            return None
        return age_on(self.date_of_birth, timezone.localdate())


class EmailVerificationToken(TimeStampedModel):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="email_tokens"
    )
    token = models.CharField(max_length=64, unique=True, default=new_token)
    used = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Token for {self.user}"

    def is_expired(self):
        return timezone.now() > self.created_at + timedelta(days=2)


class LoginActivity(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name="logins"
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    success = models.BooleanField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        verbose_name_plural = "login activity"

    def __str__(self):
        return f"{self.user or 'Unknown'}: {'success' if self.success else 'failed'}"


class TwoFactorDevice(TimeStampedModel):
    """The authenticator app of a person. Counts from the first right code on."""

    STEP = 30

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="two_factor"
    )
    secret = models.CharField(max_length=255, default=new_secret, editable=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_step = models.BigIntegerField(default=0, editable=False)

    def __str__(self):
        return f"Two-step login of {self.user}"

    def key(self) -> str:
        return decrypt(self.secret)

    def address(self) -> str:
        """What the QR code for the app says."""
        from apps.core.models import SiteSetting

        return pyotp.TOTP(self.key()).provisioning_uri(
            name=self.user.email, issuer_name=SiteSetting.load().gym_name
        )

    def verify(self, code: str) -> bool:
        """True once for the code of this half minute or of the one before."""
        key = self.key()
        if not key:
            return False
        app, now = pyotp.TOTP(key), int(timezone.now().timestamp()) // self.STEP
        for step in (now, now - 1):
            if step > self.last_step and constant_time_compare(
                app.generate_otp(step), code
            ):
                # Of two requests with the same code, only one changes the row.
                used = TwoFactorDevice.objects.filter(
                    pk=self.pk, last_step__lt=step
                ).update(last_step=step)
                self.last_step = step
                return bool(used)
        return False

    def confirm(self, code: str) -> bool:
        if not self.verify(code):
            return False
        self.confirmed_at = timezone.now()
        self.save(update_fields=["confirmed_at", "updated_at"])
        return True


class RecoveryCode(TimeStampedModel):
    """Opens the account once when the phone is lost."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recovery_codes",
    )
    code_hash = models.CharField(max_length=64, editable=False)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return f"Recovery code of {self.user}"

    def use(self) -> bool:
        unused = RecoveryCode.objects.filter(pk=self.pk, used_at=None)
        return bool(unused.update(used_at=timezone.now()))


class StaffInvite(TimeStampedModel):
    """An invitation for a colleague. They choose their own password."""

    LIFETIME = timedelta(days=7)

    email = models.EmailField()
    role = models.CharField(
        max_length=20,
        choices=[choice for choice in User.Role.choices if choice[0] != "MEMBER"],
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_invites",
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} as {self.get_role_display()}"

    def is_valid(self) -> bool:
        """Open, not too old, and sent by somebody who may still give this role."""
        from .services import roles_to_give

        return (
            self.accepted_at is None
            and self.expires_at > timezone.now()
            and self.invited_by.is_active
            and self.role in roles_to_give(self.invited_by)
            and not User.objects.filter(email__iexact=self.email).exists()
        )

    def accept(self) -> bool:
        """True for the first person who uses the invitation."""
        unused = StaffInvite.objects.filter(pk=self.pk, accepted_at=None)
        return bool(unused.update(accepted_at=timezone.now()))


class LoginCode(TimeStampedModel):
    """Six digits by email instead of the password."""

    LIFETIME = timedelta(minutes=10)
    MAX_ATTEMPTS = 5

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="login_codes"
    )
    code_hash = models.CharField(max_length=64, editable=False)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Login code for {self.user}"

    @staticmethod
    def hash(user, code: str) -> str:
        return hash_code(f"login:{user.pk}:{code}")

    def is_expired(self) -> bool:
        return self.expires_at <= timezone.now()

    def check_code(self, code: str) -> bool:
        """Counts the try first, so many requests at once do not get more tries."""
        row = LoginCode.objects.filter(
            pk=self.pk, used_at=None, attempts__lt=self.MAX_ATTEMPTS
        )
        if self.is_expired() or not row.update(attempts=models.F("attempts") + 1):
            return False
        if not constant_time_compare(self.code_hash, self.hash(self.user, code)):
            return False
        unused = LoginCode.objects.filter(pk=self.pk, used_at=None)
        return bool(unused.update(used_at=timezone.now()))
