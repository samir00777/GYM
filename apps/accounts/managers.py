from django.contrib.auth.models import BaseUserManager


class UserManager(BaseUserManager):
    """Creates users by email instead of username."""

    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        user = self.model(email=self.normalize_email(email).lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.update(
            is_staff=True, is_superuser=True, role="ADMIN", is_email_verified=True
        )
        return self.create_user(email, password, **extra_fields)
