import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel

from .managers import UserManager


def new_token():
    return secrets.token_urlsafe(32)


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

    def is_trainer(self):
        return self.role == self.Role.TRAINER

    def is_staff_role(self):
        return self.role in (
            self.Role.FRONT_DESK,
            self.Role.BRANCH_MANAGER,
            self.Role.ADMIN,
        )

    def age(self):
        if not self.date_of_birth:
            return None
        today = timezone.localdate()
        born = self.date_of_birth
        return (
            today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        )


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
