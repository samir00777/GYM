"""Membership enquiries and trial passes: admin."""

from django.contrib import admin

from .models import Enquiry, FollowUp, TrialPass


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "phone",
        "branch",
        "interest",
        "source",
        "status",
        "assigned_to",
        "created_at",
    )
    list_filter = ("status", "branch", "source", "interest", "created_at")
    search_fields = ("name", "phone", "email", "utm_source")
    list_select_related = ("branch", "assigned_to")
    autocomplete_fields = ("assigned_to",)
    date_hierarchy = "created_at"


@admin.register(FollowUp)
class FollowUpAdmin(admin.ModelAdmin):
    list_display = ("enquiry", "channel", "staff", "next_follow_up_at", "created_at")
    list_filter = ("channel", "next_follow_up_at")
    search_fields = ("enquiry__name", "enquiry__phone", "notes")
    list_select_related = ("enquiry", "staff")
    autocomplete_fields = ("enquiry", "staff")


@admin.register(TrialPass)
class TrialPassAdmin(admin.ModelAdmin):
    list_display = ("code", "enquiry", "branch", "valid_on", "used")
    list_filter = ("used", "branch", "valid_on")
    search_fields = ("code", "enquiry__name", "enquiry__phone")
    list_select_related = ("enquiry", "branch")
    autocomplete_fields = ("enquiry",)
    readonly_fields = ("code",)
