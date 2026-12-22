"""Trainer directory and profiles: business logic."""

from datetime import datetime, timedelta

from django.db.models import Q, QuerySet
from django.utils import timezone

from .models import WEEKDAYS, TrainerProfile


def public_trainers() -> QuerySet:
    """Trainers shown in the directory: everyone who still works here."""
    return (
        TrainerProfile.objects.filter(user__is_active=True, user__role="TRAINER")
        .select_related("user", "branch")
        .prefetch_related("specializations")
    )


def spoken_languages() -> list[str]:
    """Every language that at least one trainer speaks, sorted."""
    found = {
        language.strip()
        for text in public_trainers().order_by().values_list("languages", flat=True)
        for language in text.split(",")
    }
    return sorted(found - {""})


def weekly_availability(trainer: TrainerProfile) -> list[dict]:
    """Seven days, Monday first, each with the trainer's slots on that day."""
    today = timezone.localdate().weekday()
    week = [
        {"number": number, "name": name, "is_today": number == today, "slots": []}
        for number, name in WEEKDAYS
    ]
    for slot in trainer.availability.select_related("branch"):
        week[slot.weekday]["slots"].append(slot)
    return week


def has_trained_with(member, trainer: TrainerProfile) -> bool:
    """True once the member finished a personal training session with the trainer."""
    return trainer.pt_sessions.filter(member=member, status="COMPLETED").exists()


def bookable_packages(trainer: TrainerProfile) -> QuerySet:
    """Active PT packages this trainer delivers: their own and the shared ones."""
    from apps.training.models import PTPackage

    return PTPackage.objects.filter(
        Q(trainer=trainer) | Q(trainer__isnull=True), is_active=True
    )


def profile_gaps(trainer: TrainerProfile) -> list[dict]:
    """What a new trainer should still fill in before members find the profile useful."""
    checks = [
        (trainer.bio, "Write a short bio", "trainers:profile_edit"),
        (trainer.hourly_rate, "Set your hourly rate", "trainers:profile_edit"),
        (
            trainer.specializations.exists(),
            "Choose your specialisations",
            "trainers:profile_edit",
        ),
        (
            trainer.availability.exists(),
            "Add your weekly hours",
            "trainers:availability",
        ),
    ]
    return [{"title": title, "url": url} for done, title, url in checks if not done]


def build_dashboard(trainer: TrainerProfile) -> dict:
    """Today's work, open requests, clients, check-ins and this month's earnings."""
    from apps.training.services import trainer_earnings

    now, today = timezone.now(), timezone.localdate()
    day_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    day_end = day_start + timedelta(days=1)
    sessions = trainer.pt_sessions.select_related("member__user", "branch")
    classes = trainer.class_sessions.filter(is_cancelled=False).select_related(
        "class_type", "studio__branch"
    )
    return {
        "today_sessions": sessions.filter(
            starts_at__gte=day_start,
            starts_at__lt=day_end,
            status__in=["CONFIRMED", "COMPLETED"],
        ),
        "today_classes": classes.filter(
            starts_at__gte=day_start, starts_at__lt=day_end
        ),
        "requests": sessions.filter(status="REQUESTED", starts_at__gt=now)[:5],
        "next_sessions": trainer.upcoming_sessions()
        .filter(status="CONFIRMED", starts_at__gte=day_end)
        .select_related("member__user", "branch")[:5],
        "clients": trainer.active_clients_count(),
        "pending_checkins": trainer.coach_checkins.filter(trainer_reply="").count(),
        "unread_messages": trainer.user.received_messages.filter(is_read=False).count(),
        "earnings": trainer_earnings(trainer, today.replace(day=1), today),
        "gaps": profile_gaps(trainer),
    }
