"""Article rules: short texts, and publishing by hand in the admin site."""

from django.test import TestCase
from django.urls import reverse

from apps.blog.forms import ArticleCommentForm, ArticleForm
from apps.blog.models import Article
from apps.core.testing import form_error, make_user

from .test_models import make_article


class BlogRuleTests(TestCase):
    def test_short_texts(self):
        self.assertIn("8 characters", form_error(ArticleForm({"title": "Hi"}), "title"))
        form = ArticleCommentForm({"text": "ok"})
        self.assertIn("few words", form_error(form, "text"))
        form = ArticleForm({"title": "Good title here", "tags": ["9" * 40]})
        self.assertTrue(form_error(form, "tags"))

    def test_admin_publishes_and_takes_offline(self):
        boss = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        article = make_article(status="DRAFT", published_at=None)
        data = {
            "title": article.title,
            "slug": article.slug,
            "category": article.category_id,
            "excerpt": article.excerpt,
            "body": article.body,
            "status": "PUBLISHED",
        }
        url = reverse("admin:blog_article_change", args=[article.pk])
        self.assertEqual(self.client.post(url, data).status_code, 302)
        article.refresh_from_db()
        self.assertEqual((article.status, article.author), ("PUBLISHED", boss))
        self.assertIsNotNone(article.published_at)
        action = {"action": "unpublish", "_selected_action": [article.pk]}
        url = reverse("admin:blog_article_changelist")
        answer = self.client.post(url, action, follow=True)
        self.assertContains(answer, "1 back to draft.")
        self.assertEqual(Article.objects.get().status, "DRAFT")
        url = reverse("admin:blog_article_change", args=[article.pk])
        changes = {"status": "DRAFT", "title": "Warm up right", "author": boss.pk}
        self.assertEqual(self.client.post(url, {**data, **changes}).status_code, 302)
        self.assertEqual(Article.objects.get().title, "Warm up right")
        self.client.logout()
        self.assertEqual(self.client.get(article.get_absolute_url()).status_code, 404)
