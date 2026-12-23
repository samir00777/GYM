"""Community rules for people without a branch, a streak or a normal birthday."""

from datetime import date
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.community.forms import CommentForm, PostForm
from apps.community.models import Challenge, Post, Streak
from apps.community.services import _years_ago, visible_challenges
from apps.core.testing import form_error, make_branch, make_member, make_user


class CommunityRuleTests(TestCase):
    def test_branch_post_needs_a_branch(self):
        member = make_member()
        member.branch = None
        member.save()
        user = member.user
        user.home_branch = None
        user.save()
        data = {"text": "Hello", "visibility": "BRANCH"}
        form = PostForm(data, user=user)
        self.assertIn("no home branch", form_error(form, "visibility"))

    def test_comment_needs_words(self):
        self.assertTrue(form_error(CommentForm({"text": "  "}), "text"))
        form = CommentForm()
        form.cleaned_data = {"text": "  "}
        self.assertRaises(ValidationError, form.clean_text)

    def test_new_streak_is_zero(self):
        self.assertEqual(Streak(current=4).live_count(), 0)

    def test_admin_sees_the_challenges_of_every_branch(self):
        today = timezone.localdate()
        challenge = Challenge.objects.create(
            title="Branch cup",
            slug="branch-cup",
            branch=make_branch(),
            challenge_type="STEPS",
            start_date=today,
            end_date=today,
        )
        self.assertIn(challenge, visible_challenges(make_user("ADMIN")))
        self.assertNotIn(challenge, visible_challenges(make_member().user))

    def test_born_on_leap_day(self):
        self.assertEqual(_years_ago(date(2028, 2, 29), 1), date(2027, 2, 28))
        self.assertEqual(_years_ago(date(2028, 2, 29), 4), date(2024, 2, 29))

    def test_deleting_a_post_deletes_its_picture(self):
        user, storage = make_member().user, InMemoryStorage()
        self.client.force_login(user)
        with mock.patch.object(Post._meta.get_field("image"), "storage", storage):
            post = Post(author=user, text="Look")
            post.image.save("lift.png", ContentFile(b"picture"))
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse("community:post_delete", args=[post.pk]))
            self.assertFalse(storage.exists(post.image.name))
        self.assertFalse(Post.objects.exists())
