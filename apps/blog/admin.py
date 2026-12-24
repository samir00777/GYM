"""Articles and newsletter: admin site."""

from django.contrib import admin, messages

from .models import Article, ArticleComment, BlogCategory, NewsletterSubscriber, Tag
from .services import publish_article


@admin.register(BlogCategory)
class BlogCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    list_filter = ["created_at"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    list_filter = ["created_at"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ["title", "author", "category", "status", "published_at", "views"]
    list_filter = ["status", "category", "published_at"]
    search_fields = [
        "title",
        "excerpt",
        "body",
        "author__email",
        "author__first_name",
        "author__last_name",
    ]
    list_select_related = ["author", "category"]
    autocomplete_fields = ["tags"]
    autocomplete_fields = ["author"]
    readonly_fields = ["read_minutes", "views"]
    prepopulated_fields = {"slug": ["title"]}
    actions = ["publish", "unpublish"]

    @admin.action(description="Publish selected articles")
    def publish(self, request, queryset):
        done = sum(
            publish_article(article) for article in queryset.select_related("author")
        )
        self.message_user(request, f"{done} published.", messages.SUCCESS)

    @admin.action(description="Take selected articles offline")
    def unpublish(self, request, queryset):
        done = queryset.update(status=Article.Status.DRAFT, published_at=None)
        self.message_user(request, f"{done} back to draft.", messages.SUCCESS)

    def save_model(self, request, obj, form, change):
        """Setting the status to Published by hand works like the action."""
        if obj.status == Article.Status.PUBLISHED and not obj.published_at:
            obj.author = obj.author or request.user
            super().save_model(request, obj, form, change)
            publish_article(obj)
        else:
            super().save_model(request, obj, form, change)


@admin.register(ArticleComment)
class ArticleCommentAdmin(admin.ModelAdmin):
    list_display = ["user", "article", "text", "is_approved", "created_at"]
    list_filter = ["is_approved", "created_at"]
    list_editable = ["is_approved"]
    search_fields = [
        "text",
        "user__email",
        "user__first_name",
        "user__last_name",
        "article__title",
    ]
    list_select_related = ["user", "article"]
    autocomplete_fields = ["user", "article"]
    actions = ["approve"]

    @admin.action(description="Approve selected comments")
    def approve(self, request, queryset):
        done = queryset.update(is_approved=True)
        self.message_user(request, f"{done} approved.", messages.SUCCESS)


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = ["email", "is_confirmed", "created_at"]
    list_filter = ["is_confirmed", "created_at"]
    search_fields = ["email"]
