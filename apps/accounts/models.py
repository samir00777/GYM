from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user, created before the first migration. Completed in week 2."""

    class Role(models.TextChoices):
        MEMBER = "MEMBER", "Member"
        TRAINER = "TRAINER", "Trainer"
        FRONT_DESK = "FRONT_DESK", "Front desk"
        BRANCH_MANAGER = "BRANCH_MANAGER", "Branch manager"
        ADMIN = "ADMIN", "Admin"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    phone = models.CharField(max_length=15, blank=True)

    def __str__(self):
        return self.get_full_name() or self.username
