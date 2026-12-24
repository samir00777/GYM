from django.contrib import admin

from .models import PanelLayout, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "is_done", "created_at")
    list_filter = ("is_done",)
    search_fields = ("title", "owner__email", "owner__first_name", "owner__last_name")
    list_select_related = ("owner",)
    autocomplete_fields = ("owner",)


@admin.register(PanelLayout)
class PanelLayoutAdmin(admin.ModelAdmin):
    list_display = ("user", "updated_at")
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
    )
    list_select_related = ("user",)
    autocomplete_fields = ("user",)
