"""Demo data: timetable, past and coming bookings, videos and recovery slots."""

from datetime import datetime, time, timedelta
from random import Random

from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    ClassBooking,
    ClassSchedule,
    ClassSession,
    ClassType,
    FacilitySlot,
    OnDemandVideo,
    Studio,
)
from .services import book_class, book_facility

# slug, name, description, flames, kcal for 55 to 85 kg, colour, minutes.
# kcal = MET x 3.5 x kg / 200 x minutes, with MET values from the Compendium of
# Physical Activities.
TYPES = [
    (
        "barbell-strength",
        "Barbell strength",
        "Squat, bench press and deadlift in small groups, with lighter options.",
        4,
        "350-540",
        "#FF5A1F",
        60,
    ),
    (
        "hiit-circuit",
        "HIIT circuit",
        "Sled, ropes and assault bike: 30 seconds of work, 15 seconds of rest.",
        5,
        "350-540",
        "#C6FF00",
        45,
    ),
    (
        "indoor-cycling",
        "Indoor cycling",
        "Sprints and climbs to music. Choose your bike when you book.",
        4,
        "370-570",
        "#00D1FF",
        45,
    ),
    (
        "vinyasa-yoga",
        "Vinyasa yoga",
        "Flowing yoga that follows the breath. All levels, mats are here.",
        2,
        "230-360",
        "#A78BFA",
        60,
    ),
    (
        "bollywood-dance",
        "Bollywood dance",
        "Simple dance steps to Hindi film songs. No experience needed.",
        3,
        "320-490",
        "#F472B6",
        45,
    ),
    (
        "boxing",
        "Boxing",
        "Footwork, pads and heavy bag. We lend you gloves for the first class.",
        4,
        "320-490",
        "#EF4444",
        60,
    ),
    (
        "stretch-and-recover",
        "Stretch and recover",
        "Breathing and slow stretches for the day after a hard session.",
        1,
        "100-155",
        "#34D399",
        45,
    ),
]
MATS = [[f"{row}1", f"{row}2", None, f"{row}3", f"{row}4"] for row in "ABCD"]
BIKES = [[f"{row}{number}" for number in range(1, 5)] for row in "ABC"]
MAIN, CYCLE = "Main studio", "Cycling studio"

# branch, class, trainer (numbers in ctx), weekdays (0 = Monday), start, women only
TIMETABLE = [
    (0, "barbell-strength", 0, (0, 2, 4), time(7), False),
    (0, "barbell-strength", 1, (1, 3), time(7), True),
    (0, "hiit-circuit", 0, (1, 3), time(18, 30), False),
    (0, "vinyasa-yoga", 1, (0, 2, 4), time(8, 15), False),
    (0, "boxing", 0, (5,), time(8), False),
    (0, "stretch-and-recover", 1, (5,), time(9, 30), False),
    (1, "indoor-cycling", 2, (0, 2, 4), time(18, 30), False),
    (1, "boxing", 2, (1, 3), time(7), False),
    (1, "hiit-circuit", 2, (5,), time(8), False),
    (2, "vinyasa-yoga", 3, (0, 2, 4), time(7), False),
    (2, "stretch-and-recover", 3, (1, 3), time(18, 30), False),
    (3, "barbell-strength", 4, (0, 2), time(7), False),
    (3, "bollywood-dance", 5, (1, 3, 5), time(18, 30), False),
    (4, "vinyasa-yoga", 1, (1, 3), time(18, 30), False),
    (4, "indoor-cycling", 0, (0, 2), time(19, 15), False),
    (5, "hiit-circuit", 2, (0, 2), time(8), False),
]

# title, YouTube id, minutes, level, equipment, members only, class
VIDEOS = [
    ("Yoga for complete beginners", "v7AYKMP6rOE", 20, "BEGINNER", "Mat", False, 3),
    ("Full body stretch", "sTANio_2E0Q", 20, "BEGINNER", "Mat", False, 6),
    ("Low impact home workout", "gC_L9qAHVJ8", 30, "BEGINNER", "", False, 1),
    ("Full body without equipment", "UItWltVZZmE", 20, "INTERMEDIATE", "", True, 1),
    ("HIIT cardio with warm-up", "ml6cT4AZdqI", 30, "ADVANCED", "", True, 1),
]
LIVE = "https://meet.jit.si/demo-stretch-class"

# type -> (amenity of the branch, people per slot)
FACILITIES = {
    "SAUNA": ("Sauna", 4),
    "STEAM": ("Steam room", 4),
    "ICE_BATH": ("Ice bath", 2),
    "MASSAGE": ("Massage chair", 1),
}
FACILITY_HOURS = (7, 8, 9, 18, 19, 20)
PAST_WEEKS = 4


def _studio(branch, name):
    layout = BIKES if name == CYCLE else MATS
    capacity = sum(1 for row in layout for label in row if label)
    return Studio.objects.get_or_create(
        branch=branch, name=name, defaults={"capacity": capacity, "layout": layout}
    )[0]


def _add_past_sessions(schedule):
    """Classes of the last weeks, as if the daily command had always been running."""
    today, sessions = timezone.localdate(), []
    length = timedelta(minutes=schedule.class_type.duration_minutes)
    for back in range(1, PAST_WEEKS * 7 + 1):
        day = today - timedelta(days=back)
        if day.weekday() != schedule.weekday:
            continue
        starts_at = timezone.make_aware(datetime.combine(day, schedule.start_time))
        session, _ = ClassSession.objects.get_or_create(
            studio=schedule.studio,
            starts_at=starts_at,
            defaults={
                "class_type": schedule.class_type,
                "trainer": schedule.trainer,
                "ends_at": starts_at + length,
                "capacity": schedule.studio.capacity,
                "women_only": schedule.women_only,
            },
        )
        sessions.append(session)
    return sessions


def _add_past_bookings(sessions, members, rng):
    """Everybody goes to classes of the home branch while their plan covers them."""
    for member in members:
        days = set()
        for session in rng.sample(sessions, k=len(sessions)):
            day = timezone.localdate(session.starts_at)
            is_covered = member.subscriptions.filter(
                plan__includes_classes=True, start_date__lte=day, end_date__gte=day
            ).exists()
            if (
                session.studio.branch_id != member.branch_id
                or not is_covered
                or day in days
                or len(days) == 8
                or (session.women_only and member.user.gender != "F")
            ):
                continue
            days.add(day)
            taken = set(session.bookings.values_list("spot_label", flat=True))
            spots = [spot for row in session.studio.layout for spot in row if spot]
            ClassBooking.objects.create(
                session=session,
                member=member,
                spot_label=next(spot for spot in spots if spot not in taken),
                status="ATTENDED",
            )
    # One missed class, so the strike rule has something to show.
    missed = ClassBooking.objects.filter(member=members[3]).first()
    if missed:
        ClassBooking.objects.filter(pk=missed.pk).update(status="NO_SHOW")


def _add_coming_bookings(ctx):
    now, home = timezone.now(), ctx.branches[0]
    coming = ClassSession.objects.filter(
        studio__branch=home, starts_at__gt=now + timedelta(hours=26)
    ).select_related("studio", "class_type")
    member = ctx.members[0]

    def book(slug, people, **changes):
        session = coming.filter(class_type__slug=slug, women_only=False).first()
        if session is None:
            return
        if changes:
            ClassSession.objects.filter(pk=session.pk).update(**changes)
        for person in people:
            try:
                book_class(session, person)
            except ValidationError:
                continue

    book("vinyasa-yoga", [member])
    book("barbell-strength", [ctx.members[1], ctx.members[3]])
    # Two places only, so the demo member is on the waitlist.
    book("hiit-circuit", [ctx.members[1], ctx.members[3], member], capacity=2)
    book("boxing", [ctx.members[2], ctx.members[1]])
    book("stretch-and-recover", [member], is_online=True, stream_url=LIVE)


def _add_facility_slots(branches):
    now, today = timezone.now(), timezone.localdate()
    slots = []
    for branch in branches:
        amenities = {amenity.name for amenity in branch.amenities.all()}
        for facility, (amenity, capacity) in FACILITIES.items():
            if amenity not in amenities:
                continue
            for offset in range(8):
                for hour in FACILITY_HOURS:
                    day = today + timedelta(days=offset)
                    starts_at = timezone.make_aware(datetime.combine(day, time(hour)))
                    if starts_at > now:
                        slots.append(
                            FacilitySlot(
                                branch=branch,
                                facility_type=facility,
                                starts_at=starts_at,
                                capacity=capacity,
                            )
                        )
    FacilitySlot.objects.bulk_create(slots, ignore_conflicts=True)


def load(ctx):
    rng = Random(7)
    names = ("name", "description", "intensity", "calories_range", "colour")
    types = {}
    for slug, *values, minutes in TYPES:
        types[slug], _ = ClassType.objects.get_or_create(
            slug=slug,
            defaults={
                **dict(zip(names, values, strict=True)),
                "duration_minutes": minutes,
            },
        )
    past = []
    for branch, slug, trainer, weekdays, start, women_only in TIMETABLE:
        name = CYCLE if slug == "indoor-cycling" else MAIN
        studio = _studio(ctx.branches[branch], name)
        for weekday in weekdays:
            schedule, _ = ClassSchedule.objects.get_or_create(
                studio=studio,
                weekday=weekday,
                start_time=start,
                defaults={
                    "class_type": types[slug],
                    "trainer": ctx.trainers[trainer],
                    "women_only": women_only,
                },
            )
            schedule.generate_sessions()
            past += _add_past_sessions(schedule)

    type_list = list(types.values())
    for title, video, minutes, level, equipment, premium, number in VIDEOS:
        OnDemandVideo.objects.get_or_create(
            title=title,
            defaults={
                "video_url": f"https://www.youtube.com/watch?v={video}",
                "duration_minutes": minutes,
                "level": level,
                "equipment": equipment,
                "is_premium": premium,
                "class_type": type_list[number],
            },
        )

    _add_facility_slots(ctx.branches)
    if ClassBooking.objects.filter(member__in=ctx.members).exists():
        return
    _add_past_bookings(past, ctx.members, rng)
    _add_coming_bookings(ctx)
    tomorrow = timezone.localdate() + timedelta(days=1)
    sauna = FacilitySlot.objects.filter(
        branch=ctx.branches[0], facility_type="SAUNA", starts_at__date=tomorrow
    )
    book_facility(sauna.get(starts_at__hour=19), ctx.members[0])
