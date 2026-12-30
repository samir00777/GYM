from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class GoogleAccount(TimeStampedModel):
    """Which Google account opens which account of this site."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="google"
    )
    # Google never changes this number and never gives it to somebody else. An email
    # address can change, so it only helps to find an account the first time.
    google_id = models.CharField(max_length=255, unique=True)
    email = models.EmailField(help_text="The address at Google, for people to read")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Google account"

    def __str__(self):
        return self.email
