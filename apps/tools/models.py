from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class SavedCalculation(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_calculations",
    )
    calculator = models.CharField(max_length=30)
    inputs = models.JSONField(default=dict)
    result = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.calculator}, {self.created_at:%d %b %Y}"
