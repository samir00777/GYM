from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.attendance.models import CheckIn
from apps.community import services
from apps.community.models import (
    Badge,
    BuddyRequest,
    Challenge,
    ChallengeParticipant,
    MemberBadge,
    Post,
    Streak,
)
from apps.community.moderation import clean_words
from apps.core.testing import make_member, make_trainer
from apps.exercises.models import Exercise, MuscleGroup
from apps.notifications.models import Notification
from apps.progress.models import BodyMeasurement, Habit, HabitLog
from apps.workouts.models import SetLog, WorkoutSession


def make_challenge(kind="ATTENDANCE", **fields):
    today = timezone.localdate()
    number = Challenge.objects.count() + 1
    values = {
        "title": f"Challenge {number}",
        "slug": f"challenge-{number}",
        "description": "Train often.",
        "challenge_type": kind,
        "metric": "visits",
        "start_date": today - timedelta(days=5),
        "end_date": today + timedelta(days=5),
        **fields,
    }
    return Challenge.objects.create(**values)


def make_badge(code, name=None, points=10):
    name = name or code
    return Badge.objects.create(
        name=name,
        slug=name.replace(":", "-").replace(" ", "-").lower(),
        description=f"Reach {code}.",
        icon="M",
        criteria_code=code,
        points=points,
    )


def log_workout(member, *sets, days_ago=0, finished=True):
    """sets are (weight, reps) or (weight, reps, set_type)."""
    start = timezone.now() - timedelta(days=days_ago)
    session = WorkoutSession.objects.create(member=member, started_at=start)
    chest, _ = MuscleGroup.objects.get_or_create(
        name="Chest", defaults={"slug": "chest", "body_region": "UPPER"}
    )
    exercise, _ = Exercise.objects.get_or_create(
        slug="barbell-bench-press",
        defaults={"name": "Barbell Bench Press", "primary_muscle": chest},
    )
    for weight, reps, *kind in sets:
        SetLog.objects.create(
            session=session,
            exercise=exercise,
            weight_kg=weight,
            reps=reps,
            set_type=kind[0] if kind else "WORKING",
        )
    if finished:
        session.finish()
    return session


def visit(member, days_ago=0):
    return CheckIn.objects.create(
        member=member,
        branch=member.branch,
        method="QR",
        checked_in_at=timezone.now() - timedelta(days=days_ago),
    )


class CommunityModelTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.member = make_member()

    # Streaks

    def test_streak_survives_two_rest_days(self):
        for days_ago in (9, 5, 2, 0):
            streak = services.update_streak(
                self.member, self.today - timedelta(days=days_ago)
            )
        self.assertEqual((streak.current, streak.longest), (3, 3))
        self.assertEqual(streak.live_count(), 3)
        services.update_streak(self.member)
        services.update_streak(self.member, self.today - timedelta(days=30))
        self.assertEqual(Streak.objects.get().current, 3)

    def test_old_streak_counts_as_zero(self):
        streak = services.update_streak(self.member, self.today - timedelta(days=4))
        self.assertEqual((streak.current, streak.live_count()), (1, 0))

    # What a finished workout sets off

    def test_finished_workout_updates_streak_badges_and_scores(self):
        make_badge("workouts:1", "First workout")
        make_badge("bench:100", "100 kg bench")
        make_badge("dance:1", "Unknown code")
        challenge = make_challenge("VOLUME")
        services.join_challenge(challenge, self.member)
        log_workout(self.member, (80, 10), finished=False)
        self.assertFalse(MemberBadge.objects.exists())
        session = log_workout(self.member, (40, 10, "WARM_UP"), (100, 5), (90, 10))
        self.assertEqual(self.member.streak.live_count(), 1)
        self.assertEqual(
            set(MemberBadge.objects.values_list("badge__name", flat=True)),
            {"First workout", "100 kg bench"},
        )
        entry = ChallengeParticipant.objects.get()
        self.assertEqual(entry.score, 1400)
        session.notes = "Good"
        session.save()
        self.assertEqual(MemberBadge.objects.count(), 2)
        self.assertEqual(Notification.objects.filter(category="COMMUNITY").count(), 2)
        self.assertEqual(services.award_badges(self.member), [])

    def test_warm_up_sets_win_no_lift_badge(self):
        make_badge("bench:100")
        log_workout(self.member, (120, 3, "WARM_UP"), (95, 5))
        self.assertFalse(MemberBadge.objects.exists())
        progress = services.badge_progress(self.member)
        self.assertEqual([row["percent"] for row in progress.values()], [95])

    # Challenges

    def test_attendance_counts_days_inside_the_dates(self):
        challenge = make_challenge()
        visit(self.member, 20)
        visit(self.member, 1)
        visit(self.member, 1)
        self.assertTrue(services.join_challenge(challenge, self.member))
        self.assertFalse(services.join_challenge(challenge, self.member))
        self.assertEqual(ChallengeParticipant.objects.get().score, 1)
        visit(self.member)
        self.assertEqual(ChallengeParticipant.objects.get().score, 2)

    def test_steps_and_weight_loss_follow_the_logs(self):
        steps, weight = make_challenge("STEPS"), make_challenge("WEIGHT_LOSS")
        for challenge in (steps, weight):
            services.join_challenge(challenge, self.member)
        habit = Habit.objects.create(
            member=self.member, name="Steps", target=8000, unit="steps"
        )
        HabitLog.objects.create(habit=habit, value=9000)
        for days_ago, kilos in ((4, 82), (0, "80.5")):
            BodyMeasurement.objects.create(
                member=self.member,
                date=self.today - timedelta(days=days_ago),
                weight_kg=Decimal(kilos),
            )
        self.assertEqual(steps.participants.get().score, 9000)
        self.assertEqual(weight.participants.get().score, Decimal("1.5"))

    def test_ended_challenge_keeps_its_scores(self):
        challenge = make_challenge(end_date=self.today - timedelta(days=1))
        entry = ChallengeParticipant.objects.create(
            challenge=challenge, member=self.member, score=7
        )
        self.assertEqual(services.recalculate_challenge_scores(), 0)
        entry.refresh_from_db()
        self.assertEqual(entry.score, 7)
        self.assertFalse(challenge.is_live())

    # Leaderboard

    def test_leaderboard_metrics_and_filters(self):
        other = make_member()
        self.member.user.gender = "F"
        self.member.user.date_of_birth = self.today.replace(
            year=self.today.year - 30, month=1, day=1
        )
        self.member.user.save()
        log_workout(self.member, (100, 10, "WARM_UP"), (50, 10))
        log_workout(other, (100, 10))
        log_workout(other, (100, 10))
        visit(self.member)
        visit(self.member)
        visit(other, 400)

        def board(*args, **filters):
            rows = services.leaderboard(*args, **filters)
            return [(row.pk, row.value) for row in rows]

        me, them = self.member.pk, other.pk
        self.assertEqual(board("workouts"), [(them, 2), (me, 1)])
        self.assertEqual(board("volume"), [(them, 2000), (me, 500)])
        self.assertEqual(board("visits", "year"), [(me, 1)])
        self.assertEqual(board("visits", "all"), [(me, 1), (them, 1)])
        self.assertEqual(board("workouts", gender="F"), [(me, 1)])
        self.assertEqual(board("workouts", age_group="25-34"), [(me, 1)])
        self.assertEqual(board("workouts", age_group="18-24"), [])
        self.assertEqual(board("workouts", branch=other.branch), [(them, 2)])
        ranking = services.leaderboard("workouts")
        self.assertEqual(
            services.rank_in(ranking, self.member), {"rank": 2, "value": 1}
        )
        self.assertIsNone(services.rank_in(ranking, make_member()))

    # Buddies

    def test_buddies_share_branch_goal_and_hour(self):
        def at_hour(member, hour):
            moment = timezone.localtime().replace(hour=hour) - timedelta(days=2)
            CheckIn.objects.create(
                member=member, branch=member.branch, method="QR", checked_in_at=moment
            )
            return member

        branch = self.member.branch
        near = at_hour(make_member(branch), 8)
        at_hour(make_member(branch), 18)
        at_hour(make_member(branch, goal="LOSE_FAT"), 7)
        at_hour(make_member(), 7)
        make_member(branch)
        self.assertEqual(len(services.match_gym_buddies(self.member)), 3)
        at_hour(self.member, 7)
        matches = services.match_gym_buddies(self.member)
        self.assertEqual(matches, [near])
        self.assertEqual(matches[0].usual_hour, 8)
        BuddyRequest.objects.create(from_member=near, to_member=self.member)
        self.assertEqual(services.match_gym_buddies(self.member), [])
        self.member.branch = None
        self.assertEqual(services.match_gym_buddies(self.member), [])

    def test_accepted_request_tells_the_sender(self):
        other = make_member(self.member.branch)
        request = services.send_buddy_request(
            BuddyRequest(from_member=self.member, to_member=other)
        )
        services.answer_buddy_request(request, True)
        request.refresh_from_db()
        self.assertEqual(request.status, "ACCEPTED")
        self.assertEqual(self.member.user.notifications.count(), 1)

    # Feed

    def test_branch_posts_stay_in_the_branch(self):
        author = make_member(self.member.branch)
        trainer = make_trainer(self.member.branch)
        for user in (author.user, trainer.user):
            Post.objects.create(author=user, text="Hi", visibility="BRANCH")
        Post.objects.create(author=author.user, text="Hello")
        self.assertEqual(services.visible_posts(self.member.user).count(), 3)
        self.assertEqual(services.visible_posts(make_member().user).count(), 1)
        nowhere = make_member()
        nowhere.branch = None
        nowhere.save()
        self.assertEqual(services.visible_posts(nowhere.user).count(), 1)

    def test_names_and_bad_words(self):
        user = self.member.user
        user.first_name, user.last_name = "Asha", "sharma"
        self.assertEqual(services.public_name(user), "Asha S.")
        user.first_name = ""
        self.assertEqual(services.public_name(user), "Member")
        self.assertEqual(clean_words("  Classic assessment "), "Classic assessment")
        with self.assertRaisesMessage(ValidationError, "Shit"):
            clean_words("Shit day")
