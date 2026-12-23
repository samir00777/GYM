from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Public website and shared parts"

    def ready(self):
        from . import checks  # noqa: F401
