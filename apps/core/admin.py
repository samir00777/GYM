from django.contrib import admin

from .models import (
    FAQ,
    Amenity,
    Branch,
    CareerOpening,
    ConsentRecord,
    ContactMessage,
    LegalDocument,
    SiteSetting,
    StoredFile,
    TaxRegistration,
    Testimonial,
)

admin.site.site_header = "GainzFit admin"
admin.site.site_title = "GainzFit admin"
admin.site.index_title = "Manage the gym"


@admin.register(StoredFile)
class StoredFileAdmin(admin.ModelAdmin):
    """Names and sizes only. The content can be a private photo of a member."""

    list_display = ("name", "area", "size", "created_at")
    list_filter = ("area",)
    search_fields = ("name",)
    fields = ("name", "area", "size", "created_at")

    def get_queryset(self, request):
        return super().get_queryset(request).defer("data")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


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
    list_display = ("name", "description", "is_published")
    list_filter = ("is_published",)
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
    autocomplete_fields = ("assigned_to",)


@admin.register(CareerOpening)
class CareerOpeningAdmin(admin.ModelAdmin):
    list_display = ("title", "branch", "is_open", "created_at")
    list_filter = ("is_open", "branch")
    search_fields = ("title",)


@admin.register(LegalDocument)
class LegalDocumentAdmin(admin.ModelAdmin):
    list_display = (
        "kind",
        "language",
        "version",
        "is_current",
        "is_checked",
        "is_important",
        "effective_from",
    )
    list_filter = ("kind", "language", "is_current", "is_checked")
    actions = ["make_new_version", "publish"]

    def get_readonly_fields(self, request, obj=None):
        """People agreed to the published text, so it stays as it was."""
        if obj is None or not (obj.is_current or obj.consents.exists()):
            return ()
        return ("kind", "language", "version", "title", "body", "effective_from")

    @admin.action(description="Make a new version from the chosen text")
    def make_new_version(self, request, queryset):
        for document in queryset:
            copy = document.new_version()
            self.message_user(request, f"{copy} is ready. Change it, then publish it.")

    @admin.action(description="Publish the chosen version")
    def publish(self, request, queryset):
        for document in queryset:
            document.publish()
            self.message_user(request, f"{document} is on the site now.")


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    """Only to look at: a proof that somebody can change is no proof."""

    list_display = ("given_at", "user", "email", "purpose", "document", "withdrawn_at")
    list_filter = ("purpose", "source")
    list_select_related = ("user", "document")
    search_fields = ("user__email", "user__first_name", "user__last_name", "email")
    actions = ["withdraw"]

    @admin.action(description="Withdraw: the person asked for it")
    def withdraw(self, request, queryset):
        for record in queryset:
            record.withdraw()
        self.message_user(request, "The consent is withdrawn.")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
