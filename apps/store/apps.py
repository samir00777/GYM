from django.apps import AppConfig


class StoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.store"
    verbose_name = "Shop, cafe and point of sale"

    def ready(self):
        from . import signals  # noqa: F401
