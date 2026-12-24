from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class Task(TimeStampedModel):
    """One line of the to-do list on the overview. Everybody has a list of their own."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="panel_tasks"
    )
    title = models.CharField(max_length=120)
    is_done = models.BooleanField(default=False)

    class Meta:
        ordering = ["is_done", "-created_at"]

    def __str__(self):
        return self.title


class PanelLayout(TimeStampedModel):
    """Which cards of the overview a person has taken away."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="panel_layout"
    )
    hidden = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["user"]

    def __str__(self):
        return f"Overview of {self.user}"
