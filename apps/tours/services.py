"""Gym tours: business logic."""

from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Q, QuerySet
from django.urls import reverse
from django.utils import timezone

from apps.core.utils import send_templated_email

from .models import TourBooking, TourSlot

TOUR_MINUTES = 30
DAY_BEFORE = timedelta(hours=24)
HOURS_BEFORE = timedelta(hours=2)
OPEN_STATUSES = ["BOOKED", "CONFIRMED"]


def with_places(slots: QuerySet) -> QuerySet:
    """Adds places_left to each slot without a query per slot."""
    return slots.annotate(
        places_left=F("capacity")
        - Count("bookings", filter=~Q(bookings__status="CANCELLED"))
    )


def open_slots(branch=None) -> QuerySet:
    """Slots that have not started and are open for booking, full ones included."""
    slots = TourSlot.objects.filter(is_active=True, starts_at__gt=timezone.now())
    if branch is not None:
        slots = slots.filter(branch=branch)
    return with_places(slots.select_related("branch"))


def book_tour(
    slot: TourSlot,
    *,
    name: str,
    phone: str,
    email: str,
    notes: str = "",
    by_user=None,
    base_url: str = "",
    **enquiry_fields,
) -> TourBooking:
    """Book one place, tie it to the person's enquiry and send the confirmation.

    Raises ValidationError when the slot is full or closed, or when they already have
    a coming tour at this branch.
    """
    from apps.enquiries.services import link_enquiry

    with transaction.atomic():
        # Writing first takes the lock, so two people cannot both see the last place.
        TourSlot.objects.filter(pk=slot.pk).update(updated_at=timezone.now())
        slot = TourSlot.objects.select_related("branch").get(pk=slot.pk)
        coming = TourBooking.objects.filter(
            Q(phone=phone) | Q(email__iexact=email),
            slot__branch=slot.branch,
            slot__starts_at__gt=timezone.now(),
            status__in=OPEN_STATUSES,
        )
        if coming.exists():
            raise ValidationError(
                "You already have a tour booked at this branch. "
                "To change the time, cancel it with the link in your email first."
            )
        if not slot.is_bookable():
            raise ValidationError("This tour is full or closed. Pick another time.")
        booking = TourBooking.objects.create(
            slot=slot,
            enquiry=link_enquiry(
                name=name,
                phone=phone,
                email=email,
                branch=slot.branch,
                status="TOUR_BOOKED",
                by_user=by_user,
                **enquiry_fields,
            ),
            name=name,
            phone=phone,
            email=email,
            notes=notes,
        )
        _plan_reminders(booking, base_url)
        transaction.on_commit(lambda: send_tour_confirmation(booking, base_url))
    return booking


def _reminder_key(booking: TourBooking, name: str) -> str:
    return f"tour-{booking.pk}-{name}"


def _plan_reminders(booking: TourBooking, base_url: str = "") -> None:
    """People with an account get scheduled reminders, the others are mailed later.

    A reminder whose moment has already passed counts as sent: the confirmation has
    just gone out.
    """
    from django.contrib.auth import get_user_model

    from apps.notifications.services import schedule_reminder

    starts_at, now = booking.slot.starts_at, timezone.now()
    user = (
        get_user_model()
        .objects.filter(email__iexact=booking.email, is_active=True)
        .first()
    )
    context = {
        "title": f"Gym tour at {booking.slot.branch}",
        "message": f"{timezone.localtime(starts_at):%a %d %b, %I:%M %p}. "
        f"Reference {booking.reference_code}.",
        "link": reverse("tours:confirmation", args=[booking.reference_code]),
    }
    for name, before, field in (
        ("day", DAY_BEFORE, "day_reminder_sent"),
        ("hours", HOURS_BEFORE, "hours_reminder_sent"),
    ):
        send_at = starts_at - before
        if user and send_at > now:
            schedule_reminder(
                user,
                "tour_reminder",
                send_at,
                context,
                dedupe_key=_reminder_key(booking, name),
            )
        setattr(booking, field, bool(user) or send_at <= now)
    booking.save(update_fields=["day_reminder_sent", "hours_reminder_sent"])


def cancel_tour(booking: TourBooking) -> bool:
    """Free the place and drop reminders. False when the tour can no longer change."""
    from apps.notifications.models import Reminder

    if booking.status not in OPEN_STATUSES:
        return False
    with transaction.atomic():
        booking.cancel()
        Reminder.objects.filter(
            dedupe_key__in=[_reminder_key(booking, name) for name in ("day", "hours")],
            sent=False,
        ).delete()
    return True


def set_status(booking: TourBooking, status: str, staff=None, base_url="") -> None:
    """Staff outcome of a booking. Raises ValidationError when it makes no sense yet."""
    started = booking.slot.starts_at <= timezone.now()
    if status in ("COMPLETED", "NO_SHOW") and not started:
        raise ValidationError("This tour has not started yet.")
    if booking.status == status:
        return
    if status == "CANCELLED":
        if not cancel_tour(booking):
            raise ValidationError("Only an open booking can be cancelled.")
    elif status == "CONFIRMED":
        if booking.status != "BOOKED":
            raise ValidationError("Only a new booking can be confirmed.")
        booking.confirm()
    elif status == "COMPLETED":
        complete_tour(booking, staff, base_url)
    elif status == "NO_SHOW":
        if booking.status == "CANCELLED":
            raise ValidationError("This booking was cancelled.")
        booking.status = status
        booking.save(update_fields=["status", "updated_at"])
        _log_on_enquiry(booking, staff, "Did not come to the tour.")
    else:
        raise ValidationError("Pick a status from the list.")


def complete_tour(booking: TourBooking, staff=None, base_url: str = "") -> None:
    """Close the tour, plan a call for the next day and ask the visitor for feedback."""
    if booking.status == "CANCELLED":
        raise ValidationError("This booking was cancelled.")
    with transaction.atomic():
        booking.mark_completed()
        _log_on_enquiry(booking, staff, "Came to the tour.")
    if booking.email and base_url:
        path = reverse("tours:feedback", args=[booking.reference_code])
        send_templated_email(
            "How was your gym tour?",
            "tour_feedback",
            {"booking": booking, "feedback_url": f"{base_url}{path}"},
            booking.email,
            branch=booking.slot.branch,
        )


def _log_on_enquiry(booking: TourBooking, staff, text: str) -> None:
    """Add the outcome to the lead's history, with a call planned for tomorrow at 11."""
    from apps.enquiries.models import FollowUp

    if booking.enquiry is None or booking.enquiry.status in ("CONVERTED", "LOST"):
        return
    tomorrow = timezone.localdate() + timedelta(days=1)
    FollowUp.objects.create(
        enquiry=booking.enquiry,
        staff=staff,
        notes=f"{text} Reference {booking.reference_code}.",
        next_follow_up_at=timezone.make_aware(
            datetime.combine(tomorrow, datetime.min.time()) + timedelta(hours=11)
        ),
    )


# Mail and calendar


def _tour_mail(booking: TourBooking, base_url: str) -> dict:
    """What the tour mails show. Without a site address they carry no link."""
    base_url = base_url or getattr(settings, "SITE_URL", "").rstrip("/")
    path = reverse("tours:confirmation", args=[booking.reference_code])
    return {
        "booking": booking,
        "slot": booking.slot,
        "branch": booking.slot.branch,
        "minutes": TOUR_MINUTES,
        "booking_url": f"{base_url}{path}" if base_url else "",
    }


def send_tour_confirmation(booking: TourBooking, base_url: str = "") -> None:
    """Mail the booking details with a calendar file."""
    send_templated_email(
        f"Your gym tour on {timezone.localtime(booking.slot.starts_at):%d %b, %I:%M %p}",
        "tour_confirmation",
        _tour_mail(booking, base_url),
        booking.email,
        attachments=[("tour.ics", build_ics(booking), "text/calendar")],
        branch=booking.slot.branch,
    )


def send_tour_reminders(base_url: str = "") -> int:
    """Mail tours that start within 24 hours, and again within 2. Returns mails sent.

    Each reminder is claimed in the database before it goes out, so running this
    twice, or in two places at once, never sends one twice.
    """
    now, sent = timezone.now(), 0
    for before, flag, claim in (
        # Within 2 hours the day reminder is pointless, so both are claimed.
        (
            HOURS_BEFORE,
            "hours_reminder_sent",
            {"hours_reminder_sent": True, "day_reminder_sent": True},
        ),
        (DAY_BEFORE, "day_reminder_sent", {"day_reminder_sent": True}),
    ):
        due = TourBooking.objects.filter(
            status__in=OPEN_STATUSES,
            slot__starts_at__gt=now,
            slot__starts_at__lte=now + before,
            **{flag: False},
        ).select_related("slot__branch")
        for booking in due:
            claimed = TourBooking.objects.filter(pk=booking.pk, **{flag: False}).update(
                **claim
            )
            if not claimed or not booking.email:
                continue
            send_templated_email(
                f"Reminder: your gym tour at {booking.slot.branch}",
                "tour_reminder",
                _tour_mail(booking, base_url),
                booking.email,
                branch=booking.slot.branch,
            )
            sent += 1
    return sent


def build_ics(booking: TourBooking) -> str:
    """The tour as an iCalendar file (RFC 5545)."""

    def escape(text) -> str:
        text = str(text).replace("\\", "\\\\").replace(";", "\\;")
        return text.replace(",", "\\,").replace("\r", "").replace("\n", "\\n")

    def stamp(moment) -> str:
        return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")

    def fold(line: str) -> str:
        """Lines hold at most 75 bytes; longer ones continue after a space."""
        parts, current = [], ""
        for char in line:
            if len((current + char).encode()) > (74 if parts else 75):
                parts.append(current)
                current = ""
            current += char
        return "\r\n ".join([*parts, current])

    slot, branch = booking.slot, booking.slot.branch
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//GainzFit//Tours//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{booking.reference_code}@gainzfit",
        f"DTSTAMP:{stamp(booking.created_at)}",
        f"DTSTART:{stamp(slot.starts_at)}",
        f"DTEND:{stamp(slot.starts_at + timedelta(minutes=TOUR_MINUTES))}",
        f"SUMMARY:{escape(f'Gym tour at {branch}')}",
        f"LOCATION:{escape(f'{branch}, {branch.address}')}",
        f"DESCRIPTION:{escape(f'Reference {booking.reference_code}')}",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "DESCRIPTION:Gym tour",
        "TRIGGER:-PT2H",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(fold(line) for line in lines) + "\r\n"


# Virtual tours


def is_image_url(url: str) -> bool:
    """True for a link straight to a picture, which the page can show itself."""
    return url.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png", ".webp"))
