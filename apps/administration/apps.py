from django.apps import AppConfig


class AdministrationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.administration"
    verbose_name = "Staff back office"

    def ready(self):
        from . import signals  # noqa: F401
