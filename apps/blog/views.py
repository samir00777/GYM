"""Articles and newsletter: pages."""

import json

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.sitemaps import Sitemap
from django.contrib.syndication.views import Feed
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.views.generic import CreateView, DetailView, FormView, ListView, View

from apps.core.mixins import (
    HTMXTemplateMixin,
    RateLimitMixin,
    TrainerRequiredMixin,
)
from apps.core.utils import generate_unique_slug

from .forms import ArticleCommentForm, ArticleForm, NewsletterForm
from .models import Article, BlogCategory, NewsletterSubscriber, Tag
from .services import (
    announce_draft,
    articles_visible_to,
    count_view,
    published_articles,
    subscribe,
)


class ArticleListView(HTMXTemplateMixin, ListView):
    template_name = "blog/list.html"
    partial_template_name = "blog/_articles.html"
    context_object_name = "articles"
    paginate_by = 12

    def get_queryset(self):
        """Published articles, narrowed by ?category=, ?tag= and ?q=."""
        params = self.request.GET
        articles = published_articles()
        if params.get("category"):
            articles = articles.filter(category__slug=params["category"])
        if params.get("tag"):
            articles = articles.filter(tags__slug=params["tag"])
        words = params.get("q", "").strip()
        if words:
            articles = articles.filter(
                Q(title__icontains=words)
                | Q(excerpt__icontains=words)
                | Q(body__icontains=words)
            )
        return articles

    def get_context_data(self, **kwargs):
        online = Count("articles", filter=Q(articles__in=published_articles()))
        return super().get_context_data(
            categories=BlogCategory.objects.annotate(online=online).filter(
                online__gt=0
            ),
            tags=Tag.objects.annotate(online=online).filter(online__gt=0),
            newsletter_form=NewsletterForm(auto_id="newsletter_%s"),
            **kwargs,
        )


class ArticleDetailView(DetailView):
    template_name = "blog/detail.html"
    context_object_name = "article"

    def get_queryset(self):
        return articles_visible_to(self.request.user).prefetch_related("tags")

    def get_object(self, queryset=None):
        """The article; the first look in a session counts as a view."""
        article = super().get_object(queryset)
        count_view(article, self.request.session)
        return article

    def get_context_data(self, **kwargs):
        article = self.object
        return super().get_context_data(
            comments=article.comments.filter(is_approved=True).select_related("user"),
            related=article.related_articles(),
            is_draft=article.status == Article.Status.DRAFT,
            comment_form=ArticleCommentForm(),
            **kwargs,
        )


class ArticleCreateView(TrainerRequiredMixin, CreateView):
    """Writes a draft. ?draft=<slug> opens the trainer's own draft again."""

    form_class = ArticleForm
    template_name = "blog/article_form.html"

    @cached_property
    def draft(self):
        slug = self.request.GET.get("draft")
        if not slug:
            return None
        return get_object_or_404(
            Article,
            slug=slug,
            author=self.request.user,
            status=Article.Status.DRAFT,
        )

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "instance": self.draft}

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            draft=self.draft,
            my_articles=Article.objects.filter(author=self.request.user).order_by(
                "-created_at"
            )[:20],
            **kwargs,
        )

    def form_valid(self, form):
        article = form.save(commit=False)
        if self.draft is None:
            article.author = self.request.user
            article.status = Article.Status.DRAFT
            article.slug = generate_unique_slug(Article, article.title)
        article.save()
        form.save_m2m()
        if self.draft is None:
            announce_draft(article)
        messages.success(
            self.request, "Draft saved. It goes online once an admin publishes it."
        )
        return redirect(article)


class ArticleCommentCreateView(LoginRequiredMixin, CreateView):
    form_class = ArticleCommentForm
    template_name = "components/form_page.html"

    @cached_property
    def article(self):
        return get_object_or_404(published_articles(), slug=self.kwargs["slug"])

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            page_title="Write a comment",
            page_text=f"On: {self.article.title}",
            submit_label="Send comment",
            cancel_url=self.article.get_absolute_url(),
            **kwargs,
        )

    def form_valid(self, form):
        form.instance.article = self.article
        form.instance.user = self.request.user
        messages.success(
            self.request, "Thank you. Your comment appears once we have checked it."
        )
        return super().form_valid(form)

    def get_success_url(self):
        return self.article.get_absolute_url()


class NewsletterSignupView(RateLimitMixin, FormView):
    rate_scope, rate_limit = "newsletter", 10
    form_class = NewsletterForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("blog:list")
    extra_context = {
        "page_title": "Newsletter",
        "page_text": "New articles by email. We send a link first, and you are only "
        "added once you open it.",
        "submit_label": "Send me the link",
        "cancel_url": reverse_lazy("blog:list"),
    }

    def form_valid(self, form):
        # The same answer for every address, so nobody can test who is on the list.
        text = "Check your inbox and open the link to confirm your address."
        subscribe(form.cleaned_data["email"], self.request)
        if self.request.headers.get("HX-Request"):
            return HttpResponse(
                status=204, headers={"HX-Trigger": json.dumps({"gainz:toast": text})}
            )
        messages.success(self.request, text)
        return super().form_valid(form)


class NewsletterConfirmView(View):
    template_name = "blog/newsletter_confirm.html"

    def get(self, request, token):
        """The link in the mail: confirms the address."""
        subscriber = get_object_or_404(NewsletterSubscriber, token=token)
        if not subscriber.is_confirmed:
            subscriber.is_confirmed = True
            subscriber.save(update_fields=["is_confirmed", "updated_at"])
        return render(request, self.template_name, {"subscriber": subscriber})

    def post(self, request, token):
        """The button on that page: takes the address off the list."""
        get_object_or_404(NewsletterSubscriber, token=token).delete()
        messages.success(
            request, "You are off the newsletter. We deleted your address."
        )
        return redirect("blog:list")


class LatestArticlesFeed(Feed):
    title = "Gym blog"
    description = "New articles on training, food and recovery."
    link = reverse_lazy("blog:list")

    def items(self):
        return published_articles()[:20]

    def item_title(self, item):
        return item.title

    def item_description(self, item):
        return item.excerpt

    def item_link(self, item):
        return reverse("blog:detail", args=[item.slug])

    def item_pubdate(self, item):
        return item.published_at


class ArticleSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.6

    def items(self):
        return published_articles()

    def lastmod(self, item):
        return item.updated_at
