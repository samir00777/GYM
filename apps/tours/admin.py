"""Gym tours: admin."""

from django.contrib import admin

from .models import TourBooking, TourFeedback, TourSlot, VirtualTour


@admin.register(TourSlot)
class TourSlotAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "branch", "capacity", "guide", "is_active")
    list_filter = ("branch", "is_active", "starts_at")
    search_fields = ("branch__name", "guide__first_name", "guide__email")
    list_select_related = ("branch", "guide")
    autocomplete_fields = ("guide",)
    date_hierarchy = "starts_at"


@admin.register(TourBooking)
class TourBookingAdmin(admin.ModelAdmin):
    list_display = ("reference_code", "name", "phone", "slot", "status", "created_at")
    list_filter = ("status", "slot__branch", "slot__starts_at")
    search_fields = ("reference_code", "name", "phone", "email")
    list_select_related = ("slot__branch",)
    autocomplete_fields = ("slot", "enquiry")
    readonly_fields = ("reference_code",)


@admin.register(VirtualTour)
class VirtualTourAdmin(admin.ModelAdmin):
    list_display = ("title", "branch", "order", "media_url")
    list_filter = ("branch",)
    search_fields = ("title", "branch__name")
    list_select_related = ("branch",)
    list_editable = ("order",)


@admin.register(TourFeedback)
class TourFeedbackAdmin(admin.ModelAdmin):
    list_display = ("booking", "rating", "likely_to_join", "created_at")
    list_filter = ("rating", "likely_to_join")
    search_fields = ("booking__name", "booking__reference_code", "liked", "concerns")
    list_select_related = ("booking",)
    autocomplete_fields = ("booking",)
