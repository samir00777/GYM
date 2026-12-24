"""Kept apart from apps.py, which may only have one app in it."""

from django.contrib.admin.apps import AdminConfig


class PanelAdminConfig(AdminConfig):
    """Django's admin, but admin.site is our panel. Every admin.py stays as it is."""

    default_site = "apps.custom_admin.site.PanelSite"
