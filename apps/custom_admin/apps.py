from django.apps import AppConfig


class CustomAdminConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.custom_admin"
    # Python does not allow a hyphen in the name of a folder.
    verbose_name = "custom-admin"
