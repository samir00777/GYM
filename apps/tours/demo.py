"""Sample tour slots, bookings, feedback and street views."""

from datetime import datetime, time, timedelta

from django.utils import timezone

from apps.enquiries.models import Enquiry

from .models import TourBooking, TourFeedback, TourSlot, VirtualTour

TIMES = [time(9), time(12), time(18)]
DAYS_AHEAD = 14


def load(ctx):
    today, now = timezone.localdate(), timezone.now()
    for branch in ctx.branches:
        for offset in range(DAYS_AHEAD):
            for start in TIMES:
                starts_at = timezone.make_aware(
                    datetime.combine(today + timedelta(days=offset), start)
                )
                if starts_at > now:
                    TourSlot.objects.get_or_create(
                        branch=branch, starts_at=starts_at, defaults={"capacity": 3}
                    )
        if branch.latitude is not None and branch.longitude is not None:
            VirtualTour.objects.get_or_create(
                branch=branch,
                title="Street view of the area",
                defaults={
                    "media_url": "https://www.google.com/maps/@?api=1&map_action=pano"
                    f"&viewpoint={branch.latitude},{branch.longitude}"
                },
            )

    home = ctx.branches[0]
    TourSlot.objects.filter(branch=home, guide=None).update(
        guide=ctx.staff["front_desk"]
    )
    leads = Enquiry.objects.filter(branch=home, tour_bookings=None)
    slots = iter(home.tour_slots.filter(starts_at__gt=now + timedelta(days=1)))
    for enquiry in leads.filter(status="TOUR_BOOKED"):
        _book(next(slots), enquiry, "BOOKED")
    for days_ago, enquiry in enumerate(
        leads.filter(status__in=["TRIAL", "CONVERTED"]), start=2
    ):
        starts_at = timezone.make_aware(
            datetime.combine(today - timedelta(days=days_ago), time(18))
        )
        slot, _ = TourSlot.objects.get_or_create(
            branch=home,
            starts_at=starts_at,
            defaults={"capacity": 3, "guide": ctx.staff["front_desk"]},
        )
        booking = _book(slot, enquiry, "COMPLETED")
        TourFeedback.objects.create(
            booking=booking,
            rating=4,
            liked="Clean changing rooms",
            concerns="Busy in the evening",
            likely_to_join=8,
        )


def _book(slot, enquiry, status):
    return TourBooking.objects.create(
        slot=slot,
        enquiry=enquiry,
        name=enquiry.name,
        phone=enquiry.phone,
        email=enquiry.email,
        status=status,
        # Sample addresses: never mail them.
        day_reminder_sent=True,
        hours_reminder_sent=True,
    )
