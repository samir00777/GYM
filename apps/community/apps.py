from django.apps import AppConfig


class CommunityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.community"
    verbose_name = "Challenges, badges and social feed"

    def ready(self):
        from . import signals  # noqa: F401
