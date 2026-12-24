from django.contrib import admin

from .models import (
    Badge,
    BuddyRequest,
    Challenge,
    ChallengeParticipant,
    Comment,
    HighFive,
    MemberBadge,
    Post,
    Streak,
)


@admin.register(Challenge)
class ChallengeAdmin(admin.ModelAdmin):
    list_display = ["title", "challenge_type", "branch", "start_date", "end_date"]
    list_filter = ["challenge_type", "branch"]
    search_fields = ["title", "description"]
    list_select_related = ["branch"]
    prepopulated_fields = {"slug": ["title"]}


@admin.register(ChallengeParticipant)
class ChallengeParticipantAdmin(admin.ModelAdmin):
    list_display = ["challenge", "member", "score", "created_at"]
    list_filter = ["challenge"]
    search_fields = [
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "member__member_code",
        "challenge__title",
    ]
    list_select_related = ["challenge", "member__user"]
    autocomplete_fields = ["member"]
    readonly_fields = ["score"]


@admin.register(Badge)
class BadgeAdmin(admin.ModelAdmin):
    list_display = ["name", "icon", "criteria_code", "points"]
    list_filter = ["points"]
    search_fields = ["name", "criteria_code"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(MemberBadge)
class MemberBadgeAdmin(admin.ModelAdmin):
    list_display = ["member", "badge", "awarded_at"]
    list_filter = ["badge", "awarded_at"]
    search_fields = [
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "member__member_code",
        "badge__name",
    ]
    list_select_related = ["member__user", "badge"]
    autocomplete_fields = ["member"]


@admin.register(Streak)
class StreakAdmin(admin.ModelAdmin):
    list_display = ["member", "current", "longest", "last_active_date"]
    list_filter = ["last_active_date"]
    search_fields = [
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "member__member_code",
    ]
    list_select_related = ["member__user"]
    autocomplete_fields = ["member"]


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ["author", "text", "visibility", "created_at"]
    list_filter = ["visibility", "created_at"]
    search_fields = ["author__email", "author__first_name", "author__last_name", "text"]
    list_select_related = ["author"]
    autocomplete_fields = ["author", "workout_session"]


@admin.register(HighFive)
class HighFiveAdmin(admin.ModelAdmin):
    list_display = ["user", "post", "created_at"]
    list_filter = ["created_at"]
    search_fields = ["user__email", "user__first_name", "user__last_name", "post__text"]
    list_select_related = ["user", "post__author"]
    autocomplete_fields = ["user", "post"]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ["author", "text", "post", "created_at"]
    list_filter = ["created_at"]
    search_fields = ["author__email", "author__first_name", "author__last_name", "text"]
    list_select_related = ["author", "post__author"]
    autocomplete_fields = ["author", "post"]


@admin.register(BuddyRequest)
class BuddyRequestAdmin(admin.ModelAdmin):
    list_display = ["from_member", "to_member", "status", "created_at"]
    list_filter = ["status", "created_at"]
    search_fields = [
        "from_member__user__email",
        "from_member__user__first_name",
        "from_member__user__last_name",
        "to_member__user__email",
        "to_member__user__first_name",
        "to_member__user__last_name",
    ]
    list_select_related = ["from_member__user", "to_member__user"]
    autocomplete_fields = ["from_member", "to_member"]
