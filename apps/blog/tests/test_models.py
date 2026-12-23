from datetime import timedelta
from types import SimpleNamespace

from django.core import mail
from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.blog import demo
from apps.blog.models import Article, ArticleComment, BlogCategory, Tag
from apps.blog.services import publish_article, published_articles, subscribe
from apps.core.testing import make_member, make_trainer, make_user


def make_category(name="Training"):
    return BlogCategory.objects.get_or_create(name=name, slug=name.lower())[0]


def make_article(title="Warm up well", **fields):
    defaults = {
        "slug": title.lower().replace(" ", "-"),
        "category": make_category(),
        "body": "First line.\n\nSecond <b>line</b>.",
        "excerpt": f"About: {title}",
        "status": "PUBLISHED",
        "published_at": timezone.now() - timedelta(days=1),
    }
    return Article.objects.create(title=title, **{**defaults, **fields})


class BlogModelTests(TestCase):
    def test_read_minutes_follow_the_length(self):
        self.assertEqual(make_article(body="word " * 10).read_minutes, 1)
        article = make_article("Long one", body="word " * 401)
        self.assertEqual(article.read_minutes, 3)

    def test_only_articles_that_are_out_count_as_published(self):
        online = make_article()
        make_article("Draft", status="DRAFT", published_at=None)
        make_article("Later", published_at=timezone.now() + timedelta(days=1))
        self.assertEqual(list(published_articles()), [online])

    def test_related_articles_share_topics_first(self):
        tag = Tag.objects.create(name="Sleep", slug="sleep")
        article = make_article()
        same_category = make_article("Same category")
        same_tag = make_article("Same tag", category=make_category("Recovery"))
        make_article("Unrelated", category=make_category("Other"))
        make_article("Later", published_at=timezone.now() + timedelta(days=1))
        article.tags.add(tag)
        same_tag.tags.add(tag)
        self.assertEqual(list(article.related_articles()), [same_tag, same_category])

    def test_publishing_sets_the_date_and_tells_the_author(self):
        trainer = make_trainer()
        article = make_article(status="DRAFT", published_at=None, author=trainer.user)
        self.assertTrue(publish_article(article))
        article.refresh_from_db()
        self.assertEqual(article.status, "PUBLISHED")
        self.assertIsNotNone(article.published_at)
        self.assertEqual(trainer.user.notifications.count(), 1)
        self.assertFalse(publish_article(article))

    def test_newsletter_mail_has_the_link_and_is_not_repeated(self):
        request = RequestFactory().get("/")
        with self.captureOnCommitCallbacks(execute=True):
            subscriber = subscribe("asha@example.com", request)
            subscribe("asha@example.com", request)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(subscriber.token, mail.outbox[0].body)
        type(subscriber).objects.update(
            updated_at=timezone.now() - timedelta(minutes=11)
        )
        with self.captureOnCommitCallbacks(execute=True):
            subscribe("asha@example.com", request)
        self.assertEqual(len(mail.outbox), 2)

    def test_comment_text(self):
        comment = ArticleComment(user=make_user(first_name="Asha"), text="Nice read")
        self.assertEqual(str(comment), "Asha: Nice read")
        self.assertFalse(comment.is_approved)

    def test_demo_articles_are_full_length_and_load_twice(self):
        ctx = SimpleNamespace(
            trainers=[make_trainer(), make_trainer()],
            members=[make_member() for _ in range(3)],
        )
        demo.load(ctx)
        demo.load(ctx)
        self.assertEqual(published_articles().count(), 6)
        self.assertEqual(ArticleComment.objects.count(), 2)
        for article in published_articles():
            self.assertGreaterEqual(len(article.body.split()), 300, article.title)
            self.assertLessEqual(len(article.excerpt), 250)
