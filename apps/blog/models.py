import math
import secrets

from django.conf import settings
from django.db import models
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel


def new_token():
    return secrets.token_urlsafe(32)


class BlogCategory(TimeStampedModel):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "blog categories"

    def __str__(self):
        return self.name


class Tag(TimeStampedModel):
    name = models.CharField(max_length=40, unique=True)
    slug = models.SlugField(max_length=50, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Article(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"

    title = models.CharField(max_length=140)
    slug = models.SlugField(max_length=160, unique=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="articles",
    )
    category = models.ForeignKey(
        BlogCategory, on_delete=models.PROTECT, related_name="articles"
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="articles")
    cover = models.ImageField(upload_to="blog/", blank=True)
    body = models.TextField()
    excerpt = models.CharField(max_length=250)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    read_minutes = models.PositiveSmallIntegerField(default=1, editable=False)
    views = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["-published_at", "-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        self.read_minutes = self.compute_read_minutes()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("blog:detail", args=[self.slug])

    def compute_read_minutes(self):
        return max(1, math.ceil(len(self.body.split()) / 200))

    def related_articles(self):
        """Up to 3 published articles, those sharing the most tags first."""
        return (
            Article.objects.filter(
                status=self.Status.PUBLISHED, published_at__lte=timezone.now()
            )
            .exclude(pk=self.pk)
            .filter(Q(category=self.category) | Q(tags__in=self.tags.all()))
            .annotate(shared=Count("tags", filter=Q(tags__in=self.tags.all())))
            .order_by("-shared", "-published_at")
            .select_related("category", "author")[:3]
        )


class ArticleComment(TimeStampedModel):
    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="comments"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="article_comments",
    )
    text = models.TextField(max_length=1000)
    is_approved = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.user}: {self.text[:40]}"


class NewsletterSubscriber(TimeStampedModel):
    email = models.EmailField(unique=True)
    token = models.CharField(
        max_length=64, unique=True, default=new_token, editable=False
    )
    is_confirmed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.email
