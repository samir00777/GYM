from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    EmailVerificationToken,
    LoginActivity,
    LoginCode,
    RecoveryCode,
    StaffInvite,
    TwoFactorDevice,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("email",)
    list_display = (
        "email",
        "first_name",
        "last_name",
        "role",
        "home_branch",
        "is_active",
    )
    list_filter = ("role", "is_active", "home_branch")
    search_fields = ("email", "first_name", "last_name", "phone")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Personal info",
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "phone",
                    "avatar",
                    "date_of_birth",
                    "gender",
                    "preferred_language",
                )
            },
        ),
        ("GainzFit", {"fields": ("role", "home_branch", "is_email_verified")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )

    def has_add_permission(self, request):
        """Members sign up and colleagues get an invitation under People."""
        return False


@admin.register(EmailVerificationToken)
class EmailVerificationTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at", "used")
    list_filter = ("used",)
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
    )
    exclude = ("token",)


@admin.register(LoginActivity)
class LoginActivityAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "user", "success", "ip_address")
    list_filter = ("success",)
    search_fields = ("user__email", "user__first_name", "user__last_name", "ip_address")


class LookOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TwoFactorDevice)
class TwoFactorDeviceAdmin(LookOnlyAdmin):
    list_display = ("user", "confirmed_at")
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
    )


@admin.register(RecoveryCode)
class RecoveryCodeAdmin(LookOnlyAdmin):
    list_display = ("user", "created_at", "used_at")
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
    )


@admin.register(StaffInvite)
class StaffInviteAdmin(LookOnlyAdmin):
    list_display = (
        "email",
        "role",
        "branch",
        "invited_by",
        "expires_at",
        "accepted_at",
    )
    list_filter = ("role", "branch")


@admin.register(LoginCode)
class LoginCodeAdmin(LookOnlyAdmin):
    list_display = ("user", "created_at", "expires_at", "attempts", "used_at")
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
    )
