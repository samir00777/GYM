"""Demo data: PT packages, sessions with notes, messages and weekly check-ins."""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.billing.demo import record_sale

from .models import (
    ClientAssignment,
    CoachCheckIn,
    Message,
    PTPackage,
    PTPurchase,
    PTSession,
    SessionNote,
)
from .services import package_quote, send_session_reminders, week_start

# title, sessions, valid days, price, mode, nutrition coaching, trainer number
PACKAGES = [
    ("Single session", 1, 14, 1200, "IN_PERSON", False, None),
    ("Online coaching, 4 sessions", 4, 30, 3200, "ONLINE", True, None),
    ("8 sessions", 8, 45, 8800, "IN_PERSON", False, None),
    ("Barbell basics, 12 sessions", 12, 75, 14400, "IN_PERSON", False, 0),
    ("24 sessions with nutrition coaching", 24, 150, 26400, "IN_PERSON", True, None),
]
MEETING = "https://meet.jit.si/demo-online-coaching"

# summary, exercises, next focus, rating
NOTES = [
    (
        "Checked your squat depth and set the starting weights.",
        "Goblet squat 3 x 10, Romanian deadlift 3 x 10, plank 3 x 30 s",
        "Keep the heels down in the squat",
        5,
    ),
    (
        "Bench press and rows. The last set of the bench was hard but clean.",
        "Bench press 4 x 8, chest-supported row 3 x 10",
        "Pause for a moment on the chest",
        4,
    ),
    (
        "Moved from the goblet squat to the barbell.",
        "Back squat 4 x 6, walking lunge 3 x 12",
        "Brace before you bend the knees",
        5,
    ),
    (
        "Shoulder felt tight, so we kept the overhead work light.",
        "Lat pulldown 3 x 12, incline dumbbell press 3 x 10",
        "Five minutes of shoulder mobility before pressing",
        4,
    ),
    (
        "Deadlift day. The back stayed flat in every set.",
        "Deadlift 4 x 5, hip thrust 3 x 12",
        "Add 2.5 kg to the deadlift",
        None,
    ),
]

# from the member (True) or the trainer, days ago, hour, text
CHAT = [
    (
        True,
        9,
        19,
        "Hi! My shoulder felt a bit tight after Tuesday. Still fine to press?",
    ),
    (
        False,
        9,
        20,
        "Yes, but keep it light and stop if it hurts. We look at it together.",
    ),
    (True, 7, 8, "It was better today. I did the mobility drills first."),
    (False, 7, 9, "Good. Keep doing them before every upper body day."),
    (True, 2, 18, "Can we train legs in the next session?"),
    (False, 1, 10, "Sure. Eat something light an hour before, we will squat."),
]
# weight, energy, sleep, plan followed, notes, reply; the oldest week first
CHECKINS = [
    ("65.8", 3, "6.5", 70, "Busy week at work, I missed one session.", "Three good "
     "sessions still count. Plan the fourth for the weekend."),
    ("65.2", 4, "7.0", 85, "Better sleep and more protein.", "It shows in your squat."),
    ("64.6", 4, "7.5", 90, "All four sessions done.", "Well done. We add a little "
     "weight next week."),
    ("64.2", 4, "7.0", 85, "The overhead press feels stuck.", ""),
]  # fmt: skip


def _working_day(day):
    """Trainers rest on Sundays."""
    return day + timedelta(days=1) if day.weekday() == 6 else day


def _at(day, hour):
    return timezone.make_aware(datetime.combine(_working_day(day), time(hour)))


def _add_purchase(member, trainer, package, days_ago, *, done, hour):
    """A paid package with some finished sessions, about one a week."""
    today = timezone.localdate()
    price, gst = package_quote(package)
    purchase = PTPurchase.objects.create(
        member=member,
        package=package,
        trainer=trainer,
        payment=record_sale(member, "PT", price, gst, days_ago),
        sessions_used=done,
        expires_on=today + timedelta(days=package.validity_days - days_ago),
    )
    for number in range(done):
        back = days_ago - 2 - round(number * (days_ago - 4) / done)
        session = _add_session(purchase, today - timedelta(days=back), hour)
        summary, exercises, focus, rating = NOTES[number % len(NOTES)]
        SessionNote.objects.create(
            session=session,
            summary=summary,
            exercises_done=exercises,
            next_focus=focus,
            member_rating=rating,
        )
    ClientAssignment.objects.get_or_create(
        trainer=trainer, member=member, is_active=True
    )
    return purchase


def _add_session(purchase, day, hour, status="COMPLETED"):
    starts_at = _at(day, hour)
    online = purchase.package.mode == "ONLINE"
    return PTSession.objects.create(
        purchase=purchase,
        trainer=purchase.trainer,
        member=purchase.member,
        branch=None if online else purchase.trainer.branch,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=purchase.package.session_minutes),
        mode=purchase.package.mode,
        status=status,
        meeting_link=MEETING if online and status != "REQUESTED" else "",
    )


def _add_chat(member, trainer):
    today = timezone.localdate()
    for number, (by_member, days_ago, hour, text) in enumerate(CHAT, 1):
        people = (
            (member.user, trainer.user) if by_member else (trainer.user, member.user)
        )
        message = Message.objects.create(
            sender=people[0],
            recipient=people[1],
            text=text,
            is_read=number < len(CHAT),
        )
        sent = datetime.combine(today - timedelta(days=days_ago), time(hour, 12))
        Message.objects.filter(pk=message.pk).update(
            created_at=timezone.make_aware(sent)
        )


def _add_checkins(member, trainer):
    monday = week_start()
    for number, (weight, energy, sleep, followed, notes, reply) in enumerate(CHECKINS):
        CoachCheckIn.objects.create(
            member=member,
            trainer=trainer,
            week_start=monday - timedelta(weeks=len(CHECKINS) - number),
            weight_kg=Decimal(weight),
            energy=energy,
            sleep_hours=Decimal(sleep),
            adherence=followed,
            notes=notes,
            trainer_reply=reply,
        )


def _assign_plan(member, trainer):
    from apps.nutrition.models import MealPlan

    enrollment = member.enrollments.filter(is_active=True).first()
    ClientAssignment.objects.filter(
        member=member, trainer=trainer, is_active=True
    ).update(
        program=enrollment.program if enrollment else None,
        meal_plan=MealPlan.objects.filter(is_published=True).first(),
    )


def load(ctx):
    packages = [
        PTPackage.objects.get_or_create(
            title=title,
            defaults={
                "sessions_count": count,
                "validity_days": days,
                "price": price,
                "mode": mode,
                "includes_nutrition": nutrition,
                "trainer": None if trainer is None else ctx.trainers[trainer],
            },
        )[0]
        for title, count, days, price, mode, nutrition, trainer in PACKAGES
    ]
    if PTPurchase.objects.filter(member__in=ctx.members).exists():
        return
    for package in packages:
        package.refresh_from_db()
    single, online, eight, barbell, long = packages
    today = timezone.localdate()
    member, trainer = ctx.members[0], ctx.trainers[0]

    main = _add_purchase(member, trainer, barbell, 40, done=5, hour=17)
    coming = _add_session(main, today + timedelta(days=2), 17, "CONFIRMED")
    _add_session(main, today + timedelta(days=7), 17, "REQUESTED")
    second = _add_purchase(ctx.members[1], trainer, eight, 25, done=3, hour=10)
    _add_session(second, today + timedelta(days=3), 10, "REQUESTED")
    remote = _add_purchase(ctx.members[4], ctx.trainers[2], online, 12, done=1, hour=11)
    _add_session(remote, today + timedelta(days=4), 11, "REQUESTED")
    _add_purchase(ctx.members[7], ctx.trainers[4], long, 50, done=8, hour=16)
    _add_purchase(ctx.members[2], ctx.trainers[1], single, 12, done=1, hour=11)
    send_session_reminders([coming])

    _assign_plan(member, trainer)
    _add_chat(member, trainer)
    _add_checkins(member, trainer)
    Message.objects.create(
        sender=ctx.members[1].user,
        recipient=trainer.user,
        text="Is 10 in the morning still good for you?",
    )
