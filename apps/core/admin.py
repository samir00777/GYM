from django.contrib import admin

from .models import (
    FAQ,
    Amenity,
    Branch,
    CareerOpening,
    ContactMessage,
    SiteSetting,
    TaxRegistration,
    Testimonial,
)

admin.site.site_header = "GainzFit admin"
admin.site.site_title = "GainzFit admin"
admin.site.index_title = "Manage the gym"


@admin.register(SiteSetting)
class SiteSettingAdmin(admin.ModelAdmin):
    list_display = ("gym_name", "phone", "email", "gst_number")

    def has_add_permission(self, request):
        return not SiteSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TaxRegistration)
class TaxRegistrationAdmin(admin.ModelAdmin):
    list_display = ("legal_name", "gstin", "state_code", "invoice_prefix", "is_active")
    list_filter = ("is_active",)


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "area", "is_24x7", "capacity")
    list_filter = ("city", "is_24x7")
    search_fields = ("name", "city", "area")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("amenities",)


@admin.register(Amenity)
class AmenityAdmin(admin.ModelAdmin):
    list_display = ("name", "icon")
    search_fields = ("name",)


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ("name", "kg_change", "months", "is_published")
    list_filter = ("is_published",)
    search_fields = ("name", "story")


@admin.register(FAQ)
class FAQAdmin(admin.ModelAdmin):
    list_display = ("question", "category", "order")
    list_filter = ("category",)
    search_fields = ("question", "answer")


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("reference", "name", "topic", "branch", "created_at", "is_resolved")
    list_filter = ("is_resolved", "topic", "branch")
    search_fields = ("reference", "name", "email", "message")
    raw_id_fields = ("assigned_to",)


@admin.register(CareerOpening)
class CareerOpeningAdmin(admin.ModelAdmin):
    list_display = ("title", "branch", "is_open", "created_at")
    list_filter = ("is_open", "branch")
    search_fields = ("title",)
