"""Demo data: equipment, tickets, the roster, commission rules and announcements."""

from datetime import time, timedelta
from decimal import Decimal
from random import Random

from django.utils import timezone

from .models import (
    Announcement,
    CommissionRule,
    EquipmentAsset,
    MaintenanceTicket,
    StaffShift,
)
from .services import report_equipment

MACHINES = [
    ("Treadmill 1", "TM"),
    ("Treadmill 2", "TN"),
    ("Rowing machine", "RW"),
    ("Cable crossover", "CC"),
    ("Leg press", "LP"),
    ("Smith machine", "SM"),
    ("Assault bike", "AB"),
]
MORNING, EVENING = (time(6), time(14)), (time(14), time(22))
RULES = [("PT", 40), ("CLASSES", 80)]


def _add_equipment(branches, rng):
    today = timezone.localdate()
    for number, branch in enumerate(branches, 1):
        for name, code in MACHINES:
            serviced = today - timedelta(days=rng.randint(10, 100))
            EquipmentAsset.objects.get_or_create(
                serial_no=f"GF{number:02d}-{code}-01",
                defaults={
                    "branch": branch,
                    "name": name,
                    "purchase_date": today - timedelta(days=rng.randint(300, 1200)),
                    "last_serviced": serviced,
                    "next_service_due": serviced + timedelta(days=90),
                },
            )


def _add_tickets(ctx):
    machines = EquipmentAsset.objects.filter(branch=ctx.branches[0])
    if MaintenanceTicket.objects.filter(asset__branch=ctx.branches[0]).exists():
        return
    now = timezone.now()
    for name, user, text, days_ago, is_fixed in (
        (
            "Cable crossover",
            ctx.trainers[0].user,
            "The left cable was frayed near the handle.",
            21,
            True,
        ),
        (
            "Treadmill 2",
            ctx.members[0].user,
            "The belt slips when I run faster than 10 km/h.",
            1,
            False,
        ),
    ):
        ticket = report_equipment(
            MaintenanceTicket(asset=machines.get(name=name), description=text), user
        )
        opened = now - timedelta(days=days_ago)
        if is_fixed:
            ticket.resolve()
            MaintenanceTicket.objects.filter(pk=ticket.pk).update(
                resolved_at=opened + timedelta(days=2)
            )
        MaintenanceTicket.objects.filter(pk=ticket.pk).update(created_at=opened)


def _add_roster(ctx):
    """Four weeks back and two ahead: desk in the morning, trainer in the evening."""
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    people = [
        (ctx.staff["front_desk"], ctx.branches[0], MORNING, range(5)),
        (ctx.staff["manager"], ctx.branches[0], MORNING, range(5)),
        *(
            (trainer.user, trainer.branch, EVENING, range(6))
            for trainer in ctx.trainers
        ),
    ]
    for user, branch, (start, end), weekdays in people:
        if user.shifts.exists():
            continue
        StaffShift.objects.bulk_create(
            StaffShift(
                staff=user,
                branch=branch,
                date=monday + timedelta(weeks=week, days=day),
                start_time=start,
                end_time=end,
            )
            for week in range(-4, 2)
            for day in weekdays
        )


def _add_rules(ctx):
    for applies_to, percent in RULES:
        if not CommissionRule.objects.filter(
            trainer=None, applies_to=applies_to
        ).exists():
            CommissionRule.objects.create(applies_to=applies_to, percent=percent)
    CommissionRule.objects.get_or_create(
        trainer=ctx.trainers[0], applies_to="PT", defaults={"percent": Decimal(50)}
    )


# Title, text, only for the first branch, audience, first and last day from today.
ANNOUNCEMENTS = (
    (
        "Sauna closed on Sunday morning",
        "We clean and check the heater from 6 to 11. The steam room stays open.",
        True,
        "ALL",
        -1,
        6,
    ),
    (
        "Bring a friend this month",
        "Your guest passes are in your account. Ask the front desk if you need "
        "help to share one.",
        False,
        "MEMBERS",
        -3,
        25,
    ),
    (
        "Team meeting on Monday",
        "We plan the next month at 15:00 in the studio. Send your topics to your "
        "branch manager before the weekend.",
        False,
        "STAFF",
        0,
        7,
    ),
)


def _add_announcements(ctx):
    now = timezone.now()
    for title, body, first_branch, audience, starts, ends in ANNOUNCEMENTS:
        if not Announcement.objects.filter(title=title).exists():
            Announcement.objects.create(
                title=title,
                body=body,
                branch=ctx.branches[0] if first_branch else None,
                audience=audience,
                starts_at=now + timedelta(days=starts),
                ends_at=now + timedelta(days=ends),
            )


def load(ctx):
    _add_equipment(ctx.branches, Random(7))
    _add_tickets(ctx)
    _add_roster(ctx)
    _add_rules(ctx)
    _add_announcements(ctx)
