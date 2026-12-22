"""Keeps streaks, badges and challenge scores up to date with what members do."""

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from .services import award_badges, recalculate_challenge_scores, update_streak


@receiver(post_save, sender="workouts.WorkoutSession")
def on_workout_finished(sender, instance, raw=False, **kwargs):
    """Runs whenever a finished workout is saved; running twice changes nothing."""
    if raw or instance.ended_at is None:
        return
    update_streak(instance.member, timezone.localdate(instance.started_at))
    award_badges(instance.member)
    recalculate_challenge_scores(instance.member)


@receiver(post_save, sender="attendance.CheckIn")
def on_check_in(sender, instance, created, raw=False, **kwargs):
    if raw or not created or instance.member is None:
        return
    update_streak(instance.member, timezone.localdate(instance.checked_in_at))
    award_badges(instance.member)
    recalculate_challenge_scores(instance.member)


@receiver(post_save, sender="progress.BodyMeasurement")
def on_measurement(sender, instance, raw=False, **kwargs):
    if not raw:
        recalculate_challenge_scores(instance.member)


@receiver(post_save, sender="progress.HabitLog")
def on_habit_logged(sender, instance, raw=False, **kwargs):
    if not raw:
        recalculate_challenge_scores(instance.habit.member)
