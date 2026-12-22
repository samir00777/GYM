from django.apps import AppConfig


class TrainersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.trainers"
    verbose_name = "Trainer directory and profiles"

    def ready(self):
        from . import signals  # noqa: F401
