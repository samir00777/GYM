import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.community.models import (
    BuddyRequest,
    ChallengeParticipant,
    Comment,
    HighFive,
    Post,
)
from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.progress.models import BodyMeasurement

from .test_models import log_workout, make_badge, make_challenge, visit

HTMX = {"HX-Request": "true"}
MEMBER_PAGES = ("badges", "buddies")
SHARED_PAGES = ("feed", "challenges", "leaderboard")


def url(name, *args):
    return reverse(f"community:{name}", args=args)


def picture():
    file = BytesIO()
    Image.new("RGB", (20, 20)).save(file, "PNG")
    return SimpleUploadedFile("me.png", file.getvalue(), "image/png")


class CommunityViewTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.member = make_member(self.branch)
        self.user = self.member.user
        self.user.first_name, self.user.last_name = "Asha", "Sharma"
        self.user.save()
        self.client.force_login(self.user)

    def test_login_and_role_are_checked(self):
        challenge = make_challenge()
        names = [(name, ()) for name in (*SHARED_PAGES, *MEMBER_PAGES, "post_create")]
        names.append(("challenge_detail", (challenge.slug,)))
        names.append(("buddy_request", (self.member.pk,)))
        self.client.logout()
        for name, args in names:
            response = self.client.get(url(name, *args))
            self.assertEqual(response.status_code, 302, name)
            self.assertIn(reverse("accounts:login"), response.url)
        post = Post.objects.create(author=self.user, text="Hi")
        self.client.force_login(make_user("FRONT_DESK", home_branch=self.branch))
        for name in SHARED_PAGES:
            self.assertEqual(self.client.get(url(name)).status_code, 200, name)
        for name in (*MEMBER_PAGES, "post_create"):
            self.assertEqual(self.client.get(url(name)).status_code, 403, name)
        for name in ("high_five", "comment"):
            self.assertEqual(self.client.post(url(name, post.pk)).status_code, 403)
        response = self.client.post(url("join", challenge.slug))
        self.assertEqual(response.status_code, 403)

    def test_every_page_without_data(self):
        for name in (*SHARED_PAGES, *MEMBER_PAGES, "post_create"):
            self.assertEqual(self.client.get(url(name)).status_code, 200, name)
        for state in ("upcoming", "ended"):
            response = self.client.get(url("challenges"), {"state": state})
            self.assertContains(response, "No challenges here yet.")

    # Feed

    @override_settings(MEDIA_ROOT=tempfile.gettempdir())
    def test_share_a_workout_with_a_photo(self):
        session = log_workout(self.member, (50, 10))
        response = self.client.get(url("post_create"), {"workout": session.pk})
        self.assertContains(response, "selected")
        response = self.client.post(
            url("post_create"),
            {
                "text": "Good day",
                "image": picture(),
                "workout_session": session.pk,
                "visibility": "EVERYONE",
            },
        )
        self.assertRedirects(response, url("feed"))
        self.client.force_login(make_member().user)
        response = self.client.get(url("feed"))
        self.assertContains(response, "Asha S.")
        self.assertNotContains(response, "Sharma")
        self.assertContains(response, "500 kg lifted")

    def test_post_refuses_bad_input(self):
        foreign = log_workout(make_member(), (50, 10))
        for data, field, text in (
            ({}, None, "Write something, or add a photo or a workout."),
            ({"text": "this is shit"}, "text", None),
            ({"workout_session": foreign.pk}, "workout_session", None),
            (
                {"image": SimpleUploadedFile("a.png", b"not a picture")},
                "image",
                None,
            ),
        ):
            response = self.client.post(
                url("post_create"), {"visibility": "EVERYONE", **data}
            )
            errors = response.context["form"].errors
            self.assertIn(field or "__all__", errors)
            if text:
                self.assertContains(response, text)
        self.assertFalse(Post.objects.exists())

    def test_trainer_posts_without_a_workout_field(self):
        self.client.force_login(make_trainer(self.branch).user)
        response = self.client.get(url("post_create"))
        self.assertNotIn("workout_session", response.context["form"].fields)
        data = {"text": "New class", "visibility": "BRANCH"}
        self.client.post(url("post_create"), data)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(url("feed")), "New class")

    def test_feed_loads_older_posts_as_a_partial(self):
        for number in range(13):
            Post.objects.create(author=self.user, text=f"Post number {number}.")
        response = self.client.get(url("feed"))
        self.assertContains(response, 'hx-trigger="revealed"')
        self.assertNotContains(response, "Post number 0.")
        response = self.client.get(url("feed"), {"page": 2}, headers=HTMX)
        self.assertContains(response, "Post number 0.")
        self.assertNotContains(response, "<html")
        self.assertNotContains(response, 'hx-trigger="revealed"')

    def test_feed_makes_the_same_queries_for_many_posts(self):
        def add_posts(count):
            for _ in range(count):
                author = make_member(self.branch).user
                post = Post.objects.create(author=author, text="Hi")
                Comment.objects.create(post=post, author=self.user, text="Nice")

        add_posts(2)
        self.client.get(url("feed"))
        with CaptureQueriesContext(connection) as queries:
            self.client.get(url("feed"))
        add_posts(6)
        with self.assertNumQueries(len(queries)):
            self.client.get(url("feed"))

    def test_high_five_toggles(self):
        post = Post.objects.create(author=make_member(self.branch).user, text="Hi")
        target = url("high_five", post.pk)
        self.assertEqual(self.client.get(target).status_code, 405)
        response = self.client.post(target, headers=HTMX)
        self.assertContains(response, "High-five · 1")
        response = self.client.post(target, headers=HTMX)
        self.assertContains(response, "High-five · 0")
        self.assertRedirects(self.client.post(target), url("feed"))
        self.assertEqual(HighFive.objects.count(), 1)

    def test_branch_post_of_another_branch_is_not_found(self):
        post = Post.objects.create(
            author=make_member().user, text="Secret", visibility="BRANCH"
        )
        self.assertNotContains(self.client.get(url("feed")), "Secret")
        for name in ("high_five", "comment", "post_delete"):
            response = self.client.post(url(name, post.pk), {"text": "Hi"})
            self.assertEqual(response.status_code, 404, name)

    def test_comments(self):
        author = make_member(self.branch).user
        post = Post.objects.create(author=author, text="Hi")
        target = url("comment", post.pk)
        self.assertContains(self.client.get(target), "Comment on a post")
        response = self.client.post(target, {"text": "you bitch"}, headers=HTMX)
        self.assertContains(response, "Please remove the word")
        self.assertEqual(self.client.post(target, {"text": " "}).status_code, 200)
        self.assertFalse(Comment.objects.exists())
        response = self.client.post(target, {"text": "Well done"}, headers=HTMX)
        self.assertContains(response, "Well done")
        self.assertRedirects(self.client.post(target, {"text": "Bye"}), url("feed"))
        self.assertEqual(author.notifications.count(), 2)

    def test_who_may_delete_a_post(self):
        def post():
            return Post.objects.create(author=self.user, text="Hi")

        for user, status in (
            (self.user, 302),
            (make_user("ADMIN"), 302),
            (make_user("BRANCH_MANAGER", home_branch=self.branch), 302),
            (make_user("BRANCH_MANAGER", home_branch=make_branch()), 404),
            (make_member(self.branch).user, 404),
        ):
            self.client.force_login(user)
            response = self.client.post(url("post_delete", post().pk))
            self.assertEqual(response.status_code, status, user.role)

    # Challenges

    def test_join_a_challenge(self):
        challenge = make_challenge(branch=self.branch, prize="Volt tee")
        visit(self.member, 1)
        detail = url("challenge_detail", challenge.slug)
        self.assertContains(self.client.get(detail), "Join this challenge")
        self.assertEqual(self.client.get(url("join", challenge.slug)).status_code, 405)
        response = self.client.post(url("join", challenge.slug), follow=True)
        self.assertContains(response, "data-celebrate")
        self.assertContains(response, "Asha S. (you)")
        self.assertEqual(ChallengeParticipant.objects.get().score, 1)
        self.client.post(url("join", challenge.slug))
        self.assertEqual(ChallengeParticipant.objects.count(), 1)
        self.assertContains(self.client.get(url("challenges")), "You are in")
        response = self.client.get(detail, headers=HTMX)
        self.assertNotContains(response, "<html")

    def test_challenge_of_another_branch_and_ended_challenge(self):
        foreign = make_challenge(branch=make_branch())
        for response in (
            self.client.get(url("challenge_detail", foreign.slug)),
            self.client.post(url("join", foreign.slug)),
        ):
            self.assertEqual(response.status_code, 404)
        self.assertNotContains(self.client.get(url("challenges")), foreign.title)
        ended = make_challenge(end_date=timezone.localdate() - timedelta(days=1))
        self.client.post(url("join", ended.slug))
        self.assertFalse(ChallengeParticipant.objects.exists())
        response = self.client.get(url("challenges"), {"state": "ended"})
        self.assertContains(response, ended.title)

    def test_weight_loss_board_shows_no_weights(self):
        challenge = make_challenge("WEIGHT_LOSS", metric="points")
        for days_ago, kilos in ((3, "91.3"), (0, "90.1")):
            BodyMeasurement.objects.create(
                member=self.member,
                date=timezone.localdate() - timedelta(days=days_ago),
                weight_kg=kilos,
            )
        self.client.post(url("join", challenge.slug))
        response = self.client.get(url("challenge_detail", challenge.slug))
        self.assertContains(response, "1.2")
        self.assertNotContains(response, "91.3")
        self.assertNotContains(response, "90.1")

    # Leaderboard, badges and buddies

    def test_leaderboard(self):
        log_workout(self.member, (50, 10))
        response = self.client.get(url("leaderboard"), {"metric": "volume"})
        self.assertContains(response, "Asha S. (you)")
        self.assertContains(response, "500")
        self.client.force_login(make_member().user)
        response = self.client.get(url("leaderboard"), {"metric": "volume"})
        self.assertContains(response, "Asha S.")
        self.assertNotContains(response, "Sharma")
        response = self.client.get(
            url("leaderboard"), {"branch": make_branch().pk}, headers=HTMX
        )
        self.assertContains(response, "Nobody is on this leaderboard yet")
        self.assertNotContains(response, "<html")
        response = self.client.get(url("leaderboard"), {"metric": "height"})
        self.assertEqual(response.status_code, 200)

    def test_badges_show_progress(self):
        make_badge("workouts:1", "First workout")
        make_badge("workouts:4", "Four workouts")
        log_workout(self.member, (50, 10))
        response = self.client.get(url("badges"))
        self.assertEqual(
            [b.name for b in response.context["earned"]], ["First workout"]
        )
        self.assertContains(response, "1 of 4")

    def test_ask_and_answer_a_buddy(self):
        other = make_member(self.branch)
        other.user.phone = "9876543210"
        other.user.save()
        target = url("buddy_request", other.pk)
        response = self.client.get(url("buddies"))
        self.assertContains(response, target)
        self.assertNotContains(response, "9876543210")
        self.assertContains(self.client.get(target), "Ask a gym buddy")
        response = self.client.post(target, {"message": "Mornings?"})
        self.assertRedirects(response, url("buddies"))
        response = self.client.post(target, {"message": "Hello?"})
        self.assertContains(response, "You already asked this member.")
        self.assertContains(self.client.get(url("buddies")), "Waiting for an answer")

        self.client.force_login(other.user)
        self.assertContains(self.client.get(url("buddies")), "Mornings?")
        back = url("buddy_request", self.member.pk)
        response = self.client.post(back, {"message": "Me too"})
        self.assertContains(response, "This member already asked you.")
        self.client.post(back, {"answer": "accept"})
        self.assertEqual(BuddyRequest.objects.get().status, "ACCEPTED")
        self.assertEqual(self.client.post(back, {"answer": "accept"}).status_code, 404)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(url("buddies")), "9876543210")

    def test_declined_request_shares_nothing(self):
        other = make_member(self.branch)
        BuddyRequest.objects.create(from_member=self.member, to_member=other)
        self.client.force_login(other.user)
        self.client.post(url("buddy_request", self.member.pk), {"answer": "decline"})
        self.assertEqual(BuddyRequest.objects.get().status, "DECLINED")
        self.assertFalse(self.user.notifications.exists())

    def test_only_matching_members_can_be_asked(self):
        for stranger in (make_member(), make_member(self.branch, goal="LOSE_FAT")):
            response = self.client.get(url("buddy_request", stranger.pk))
            self.assertEqual(response.status_code, 404)
        response = self.client.post(url("buddy_request", self.member.pk), {})
        self.assertContains(response, "You cannot ask yourself.")
