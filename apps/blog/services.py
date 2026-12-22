"""Articles and newsletter: business logic."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import F, Q, QuerySet
from django.urls import reverse
from django.utils import timezone

from apps.core.utils import send_templated_email

from .models import Article, NewsletterSubscriber

RESEND_AFTER = timedelta(minutes=10)
VIEWED_KEY = "blog_viewed"


def published_articles() -> QuerySet:
    """Articles everybody may read now, newest first."""
    return Article.objects.filter(
        status=Article.Status.PUBLISHED, published_at__lte=timezone.now()
    ).select_related("category", "author")


def articles_visible_to(user) -> QuerySet:
    """Published articles, plus a writer's own drafts. Admins see every draft."""
    articles = Article.objects.select_related("category", "author")
    if user.is_authenticated and user.role == "ADMIN":
        return articles
    readable = Q(status=Article.Status.PUBLISHED, published_at__lte=timezone.now())
    if user.is_authenticated:
        readable |= Q(author=user)
    return articles.filter(readable)


def count_view(article: Article, session) -> None:
    """Add one view the first time a session opens a published article."""
    seen = session.get(VIEWED_KEY, [])
    if article.status != Article.Status.PUBLISHED or article.pk in seen:
        return
    Article.objects.filter(pk=article.pk).update(views=F("views") + 1)
    article.views += 1
    session[VIEWED_KEY] = [*seen, article.pk]


def publish_article(article: Article) -> bool:
    """Put a draft online and tell its author. False when it already was."""
    from apps.administration.services import log_action
    from apps.notifications.services import notify

    if article.status == Article.Status.PUBLISHED and article.published_at:
        return False
    article.status = Article.Status.PUBLISHED
    article.published_at = article.published_at or timezone.now()
    article.save()
    log_action("UPDATE", "Article", article.pk, {"status": ["DRAFT", "PUBLISHED"]})
    if article.author:
        notify(
            article.author,
            "Your article is online",
            f"{article.title} was published.",
            article.get_absolute_url(),
        )
    return True


def announce_draft(article: Article) -> None:
    """Ask the admins to review a new draft."""
    from apps.notifications.services import notify

    link = reverse("admin:blog_article_change", args=[article.pk])
    for admin in get_user_model().objects.filter(role="ADMIN", is_active=True):
        notify(
            admin,
            "Article to review",
            f"{article.author} wrote: {article.title}",
            link,
        )


def send_newsletter_confirmation(subscriber: NewsletterSubscriber, request) -> None:
    """Mail the link that confirms a newsletter sign-up."""
    link = request.build_absolute_uri(
        reverse("blog:newsletter_confirm", args=[subscriber.token])
    )
    send_templated_email(
        "Confirm your newsletter sign-up",
        "newsletter_confirm",
        {"link": link},
        subscriber.email,
    )


def subscribe(email: str, request) -> NewsletterSubscriber:
    """Add an address as unconfirmed and mail it, at most once in 10 minutes."""
    subscriber, is_new = NewsletterSubscriber.objects.get_or_create(email=email)
    if subscriber.is_confirmed:
        return subscriber
    if is_new or subscriber.updated_at < timezone.now() - RESEND_AFTER:
        subscriber.save(update_fields=["updated_at"])
        send_newsletter_confirmation(subscriber, request)
    return subscriber
