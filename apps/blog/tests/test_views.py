from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.blog.models import Article, ArticleComment, NewsletterSubscriber, Tag
from apps.core.testing import make_member, make_trainer, make_user

from .test_models import make_article, make_category


class BlogViewTests(TestCase):
    def setUp(self):
        self.trainer = make_trainer()

    def draft(self, **fields):
        return make_article(
            "My draft",
            status="DRAFT",
            published_at=None,
            author=self.trainer.user,
            **fields,
        )

    def article_data(self, **changes):
        return {
            "title": "How to squat well",
            "category": make_category().pk,
            "excerpt": "Three cues for a better squat.",
            "body": "word " * 120,
            **changes,
        }

    def test_list_without_articles(self):
        response = self.client.get(reverse("blog:list"))
        self.assertContains(response, "No articles have been published yet")

    def test_list_filters(self):
        tag = Tag.objects.create(name="Sleep", slug="sleep")
        make_article("Bench basics").tags.add(tag)
        make_article("Eat dal", category=make_category("Nutrition"))
        self.draft()
        page = reverse("blog:list")
        for params, titles in (
            ({}, {"Bench basics", "Eat dal"}),
            ({"category": "nutrition"}, {"Eat dal"}),
            ({"tag": "sleep"}, {"Bench basics"}),
            ({"q": "bench"}, {"Bench basics"}),
            ({"q": "nothing here"}, set()),
        ):
            with self.subTest(params):
                response = self.client.get(page, params)
                found = {article.title for article in response.context["articles"]}
                self.assertEqual(found, titles)
        self.assertContains(response, "No article matches this search")
        response = self.client.get(page, headers={"HX-Request": "true"})
        self.assertTemplateNotUsed(response, "base.html")

    def test_list_has_pages(self):
        for number in range(13):
            make_article(f"Article {number}")
        response = self.client.get(reverse("blog:list"), {"page": 2})
        self.assertEqual(len(response.context["articles"]), 1)

    def test_detail_escapes_text_and_counts_one_view_a_session(self):
        article = make_article()
        for _ in range(2):
            response = self.client.get(article.get_absolute_url())
        self.assertContains(response, "<p>First line.</p>")
        self.assertContains(response, "&lt;b&gt;line&lt;/b&gt;")
        article.refresh_from_db()
        self.assertEqual(article.views, 1)
        self.client_class().get(article.get_absolute_url())
        article.refresh_from_db()
        self.assertEqual(article.views, 2)

    def test_drafts_are_private(self):
        page = self.draft().get_absolute_url()
        self.assertEqual(self.client.get(page).status_code, 404)
        for user, status in (
            (make_member().user, 404),
            (make_trainer().user, 404),
            (self.trainer.user, 200),
            (make_user("ADMIN"), 200),
        ):
            self.client.force_login(user)
            self.assertEqual(self.client.get(page).status_code, status)
        self.assertEqual(Article.objects.get().views, 0)

    def test_only_trainers_write(self):
        page = reverse("blog:create")
        self.assertRedirects(
            self.client.get(page),
            f"{reverse('accounts:login')}?next={page}",
            fetch_redirect_response=False,
        )
        self.client.force_login(make_member().user)
        self.assertEqual(self.client.get(page).status_code, 403)
        self.client.force_login(self.trainer.user)
        self.assertContains(self.client.get(page), "You have not written an article")

    def test_trainer_saves_a_draft_and_admins_hear_about_it(self):
        admin = make_user("ADMIN")
        self.client.force_login(self.trainer.user)
        response = self.client.post(
            reverse("blog:create"),
            self.article_data(status="PUBLISHED"),
            follow=True,
        )
        self.assertContains(response, "This is a draft")
        article = Article.objects.get()
        self.assertEqual((article.status, article.author), ("DRAFT", self.trainer.user))
        self.assertEqual(admin.notifications.count(), 1)

    def test_article_form_refuses_short_text_and_repeated_titles(self):
        make_article("How to squat well")
        self.client.force_login(self.trainer.user)
        response = self.client.post(
            reverse("blog:create"),
            self.article_data(title="how to SQUAT well", body="Too short"),
        )
        form = response.context["form"]
        self.assertTrue(form.has_error("title"))
        self.assertTrue(form.has_error("body"))

    def test_trainer_edits_only_an_own_draft(self):
        draft = self.draft()
        page = f"{reverse('blog:create')}?draft={draft.slug}"
        self.client.force_login(make_trainer().user)
        self.assertEqual(self.client.get(page).status_code, 404)
        self.client.force_login(self.trainer.user)
        self.assertContains(self.client.get(page), "Edit draft")
        self.client.post(page, self.article_data())
        draft.refresh_from_db()
        self.assertEqual(draft.title, "How to squat well")
        self.assertEqual(draft.slug, "my-draft")
        Article.objects.update(status="PUBLISHED", published_at=timezone.now())
        self.assertEqual(self.client.get(page).status_code, 404)

    def test_comments_wait_for_approval(self):
        article = make_article()
        page = reverse("blog:comment", args=[article.slug])
        self.assertEqual(self.client.post(page, {"text": "Hello"}).status_code, 302)
        self.assertFalse(ArticleComment.objects.exists())
        self.client.force_login(make_member().user)
        self.assertContains(self.client.get(page), "Write a comment")
        response = self.client.post(page, {"text": "Very helpful"}, follow=True)
        self.assertNotContains(response, "Very helpful")
        ArticleComment.objects.update(is_approved=True)
        self.assertContains(self.client.get(article.get_absolute_url()), "Very helpful")
        response = self.client.post(page, {"text": "Buy at https://spam.example"})
        self.assertTrue(response.context["form"].has_error("text"))

    def test_no_comments_on_drafts(self):
        self.client.force_login(self.trainer.user)
        page = reverse("blog:comment", args=[self.draft().slug])
        self.assertEqual(self.client.post(page, {"text": "Hello"}).status_code, 404)

    def test_newsletter_double_opt_in_and_out(self):
        page = reverse("blog:newsletter")
        self.assertContains(self.client.get(page), "Send me the link")
        with self.captureOnCommitCallbacks(execute=True):
            answer = self.client.post(page, {"email": "Asha@Example.com"})
        self.assertRedirects(answer, reverse("blog:list"))
        subscriber = NewsletterSubscriber.objects.get(email="asha@example.com")
        self.assertFalse(subscriber.is_confirmed)
        link = reverse("blog:newsletter_confirm", args=[subscriber.token])
        self.assertIn(link, mail.outbox[0].body)
        self.assertContains(self.client.get(link), "asha@example.com")
        subscriber.refresh_from_db()
        self.assertTrue(subscriber.is_confirmed)
        self.client.post(page, {"email": "asha@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.client.post(link)
        self.assertFalse(NewsletterSubscriber.objects.exists())
        self.assertEqual(self.client.get(link).status_code, 404)

    def test_newsletter_refuses_a_wrong_address(self):
        response = self.client.post(reverse("blog:newsletter"), {"email": "nope"})
        self.assertTrue(response.context["form"].has_error("email"))
        response = self.client.post(
            reverse("blog:newsletter"),
            {"email": "asha@example.com"},
            headers={"HX-Request": "true"},
        )
        self.assertIn("gainz:toast", response["HX-Trigger"])

    def test_feed_and_sitemap_list_published_articles(self):
        make_article("Bench basics")
        self.draft()
        make_article("Later", published_at=timezone.now() + timedelta(days=1))
        for page in (reverse("blog:feed"), "/sitemap.xml"):
            response = self.client.get(page)
            self.assertContains(response, "bench-basics")
            self.assertNotContains(response, "my-draft")
            self.assertNotContains(response, "later")

    def test_admin_publishes_with_the_action(self):
        draft = self.draft()
        comment = ArticleComment.objects.create(
            article=draft, user=self.trainer.user, text="Hello"
        )
        admin = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        self.client.post(
            reverse("admin:blog_article_changelist"),
            {"action": "publish", "_selected_action": [draft.pk]},
        )
        draft.refresh_from_db()
        self.assertEqual(draft.status, "PUBLISHED")
        self.assertIsNotNone(draft.published_at)
        self.client.post(
            reverse("admin:blog_articlecomment_changelist"),
            {"action": "approve", "_selected_action": [comment.pk]},
        )
        comment.refresh_from_db()
        self.assertTrue(comment.is_approved)
