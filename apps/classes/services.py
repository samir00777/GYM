from datetime import datetime, time, timedelta
from urllib.parse import parse_qs, urlparse

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.urls import reverse
from django.utils import timezone

from .models import (
    ClassBooking,
    ClassSession,
    FacilityBooking,
    FacilitySlot,
    WaitlistEntry,
)

STRIKE_LIMIT = 3
STRIKE_WINDOW = timedelta(days=30)
STRIKE_BLOCK = timedelta(days=7)
REMINDER_BEFORE = timedelta(hours=24)
# How long before a class a check-in still counts as coming to it.
EARLY_ARRIVAL = timedelta(hours=3)
NO_SHOW_AFTER = timedelta(hours=1)


# Strikes


def recent_strikes(member):
    """No-shows and late cancels of the last 30 days that did not cost a credit."""
    now = timezone.now()
    return (
        member.class_bookings.filter(
            Q(status=ClassBooking.Status.NO_SHOW)
            | Q(status=ClassBooking.Status.CANCELLED, is_late_cancel=True),
            used_credit=False,
            session__starts_at__range=(now - STRIKE_WINDOW, now + STRIKE_WINDOW),
        )
        .select_related("session")
        .order_by("-session__starts_at")
    )


def blocked_until(member) -> datetime | None:
    """End of the booking block after three strikes, or None."""
    strikes = list(recent_strikes(member)[:STRIKE_LIMIT])
    if len(strikes) < STRIKE_LIMIT:
        return None
    until = strikes[0].session.starts_at + STRIKE_BLOCK
    return until if until > timezone.now() else None


# Booking


def _credits(member) -> int:
    from apps.billing.models import CreditWallet

    wallet = CreditWallet.objects.filter(member=member).first()
    return wallet.available() if wallet else 0


def pays_with(member, session: ClassSession) -> str:
    """ "membership" or "credit": what covers this class. Raises when nothing does."""
    from apps.billing.services import membership_for

    branch = None if session.is_online else session.studio.branch
    try:
        subscription = membership_for(
            member, branch, timezone.localdate(session.starts_at)
        )
        if subscription.plan.includes_classes:
            return "membership"
        problem = ValidationError(
            "This plan does not include classes. Buy a class pack to book.",
            code="no_classes",
        )
    except ValidationError as error:
        problem = error  # Python drops "error" after this block.
    if _credits(member):
        return "credit"
    raise problem


def check_class_booking(session: ClassSession, member) -> str:
    """Every rule except free spots. Returns what pays for the class."""
    if session.is_cancelled:
        raise ValidationError("This class is cancelled.")
    if session.starts_at <= timezone.now():
        raise ValidationError("This class has already started.")
    if session.women_only and member.user.gender != "F":
        raise ValidationError("This class is for women only.")
    until = blocked_until(member)
    if until:
        raise ValidationError(
            f"Three missed or late-cancelled classes in 30 days. You can book again "
            f"on {timezone.localtime(until):%d %b, %I:%M %p}."
        )
    same_time = member.class_bookings.filter(
        status=ClassBooking.Status.BOOKED,
        session__starts_at__lt=session.ends_at,
        session__ends_at__gt=session.starts_at,
    ).exclude(session=session)
    if same_time.exists():
        raise ValidationError("You already have a class at that time.")
    return pays_with(member, session)


def spot_labels(session: ClassSession) -> list[str]:
    return [label for row in session.studio.layout or [] for label in row if label]


def taken_spots(session: ClassSession) -> set[str]:
    return set(
        session.bookings.exclude(status=ClassBooking.Status.CANCELLED)
        .exclude(spot_label="")
        .values_list("spot_label", flat=True)
    )


def _pick_spot(session: ClassSession, wanted: str) -> str:
    """The wanted spot, or the first free one of a studio with a map."""
    labels, taken = spot_labels(session), taken_spots(session)
    if wanted:
        if wanted not in labels:
            raise ValidationError("This spot is not on the map. Choose another one.")
        if wanted in taken:
            raise ValidationError(
                f"Spot {wanted} has just been taken. Choose another one."
            )
        return wanted
    return next((label for label in labels if label not in taken), "")


def book_class(
    session: ClassSession, member, spot_label: str = ""
) -> ClassBooking | WaitlistEntry:
    """Book a spot, or join the waitlist of a full class. Refusals are ValidationErrors.

    A credit is spent on a booking, never on a waitlist place.
    """
    from apps.members.models import MemberProfile
    from apps.notifications.services import notify

    try:
        with transaction.atomic():
            session = (
                ClassSession.objects.select_for_update()
                .select_related("studio__branch", "class_type")
                .get(pk=session.pk)
            )
            member = (
                MemberProfile.objects.select_for_update()
                .select_related("user")
                .get(pk=member.pk)
            )
            if (
                session.bookings.filter(member=member)
                .exclude(status=ClassBooking.Status.CANCELLED)
                .exists()
            ):
                raise ValidationError("You have already booked this class.")
            entry = session.waitlist.filter(member=member).first()
            pays = check_class_booking(session, member)
            if session.is_full():
                if entry:
                    raise ValidationError("You are already on the waitlist.")
                last = session.waitlist.order_by("-position").first()
                return WaitlistEntry.objects.create(
                    session=session,
                    member=member,
                    position=last.position + 1 if last else 1,
                )
            spot = _pick_spot(session, spot_label)
            used_credit = pays == "credit"
            if used_credit and not member.credit_wallet.spend():
                raise ValidationError("You have no class credits left.")
            if entry:
                booking = entry.promote(spot, used_credit)
            else:
                booking = ClassBooking.objects.create(
                    session=session,
                    member=member,
                    spot_label=spot,
                    used_credit=used_credit,
                )
            _plan_reminder(booking)
    except IntegrityError as error:
        raise ValidationError(
            "Somebody was faster. Choose another spot and try again."
        ) from error
    notify(
        member.user,
        "Class booked",
        f"{_describe(session)}{_spot_text(booking)}.",
        reverse("classes:session_detail", args=[session.pk]),
        "BOOKING",
    )
    return booking


def _describe(session: ClassSession) -> str:
    when = timezone.localtime(session.starts_at)
    place = "online" if session.is_online else f"at {session.studio.branch}"
    return f"{session.class_type.name}, {when:%a %d %b, %I:%M %p}, {place}"


def _spot_text(booking: ClassBooking) -> str:
    return f", spot {booking.spot_label}" if booking.spot_label else ""


def _reminder_key(booking: ClassBooking) -> str:
    return f"class:{booking.pk}"


def _plan_reminder(booking: ClassBooking) -> None:
    from apps.notifications.services import schedule_reminder

    session = booking.session
    send_at = session.starts_at - REMINDER_BEFORE
    if send_at <= timezone.now():
        return
    schedule_reminder(
        booking.member.user,
        "class_tomorrow",
        send_at,
        {
            "title": f"{session.class_type.name} tomorrow",
            "message": f"{_describe(session)}{_spot_text(booking)}. "
            "Cancel in time if you cannot come.",
            "link": reverse("classes:session_detail", args=[session.pk]),
        },
        dedupe_key=_reminder_key(booking),
    )


def _drop_reminders(bookings) -> None:
    from apps.notifications.models import Reminder

    Reminder.objects.filter(
        dedupe_key__in=[_reminder_key(booking) for booking in bookings], sent=False
    ).delete()


def cancel_booking(booking: ClassBooking) -> None:
    """Cancel a booked class and give the spot to the waitlist.

    In time, a credit comes back. Late, the credit is lost, or a member who booked with
    a membership gets a strike.
    """
    with transaction.atomic():
        booking = (
            ClassBooking.objects.select_for_update()
            .select_related("session__studio__branch", "session__class_type")
            .get(pk=booking.pk)
        )
        if booking.status != ClassBooking.Status.BOOKED:
            raise ValidationError("This booking cannot be cancelled any more.")
        if booking.session.starts_at <= timezone.now():
            raise ValidationError("This class has already started.")
        booking.cancel()
        if booking.used_credit and not booking.is_late_cancel:
            _return_credit(booking)
        _drop_reminders([booking])
        promote_waitlist(booking.session)


def _return_credit(booking: ClassBooking) -> None:
    """Give the credit back, with a week to use it if the pack has run out meanwhile."""
    wallet = booking.member.credit_wallet
    has_expired = wallet.expires_on and wallet.expires_on < timezone.localdate()
    wallet.add(1, validity_days=7 if has_expired else None)
    booking.used_credit = False
    booking.save(update_fields=["used_credit", "updated_at"])


def promote_waitlist(session: ClassSession) -> list[ClassBooking]:
    """Fill free spots with the first people on the waitlist who may still book."""
    from apps.notifications.services import notify

    promoted = []
    with transaction.atomic():
        session = (
            ClassSession.objects.select_for_update()
            .select_related("studio__branch", "class_type")
            .get(pk=session.pk)
        )
        free = session.spots_left()
        for entry in session.waitlist.select_related("member__user"):
            if free <= len(promoted):
                break
            member = entry.member
            try:
                used_credit = check_class_booking(session, member) == "credit"
            except ValidationError:
                continue
            if used_credit and not member.credit_wallet.spend():
                continue
            booking = entry.promote(_pick_spot(session, ""), used_credit)
            _plan_reminder(booking)
            promoted.append(booking)
    for booking in promoted:
        notify(
            booking.member.user,
            "You have a spot",
            f"A spot opened up: {_describe(session)}{_spot_text(booking)}. "
            "Cancel it if you cannot come.",
            reverse("classes:session_detail", args=[session.pk]),
            "BOOKING",
        )
    return promoted


def with_place(entries):
    """Adds place: 1 for the first person in line, whatever gaps the positions have."""
    ahead = Count(
        "session__waitlist", filter=Q(session__waitlist__position__lt=F("position"))
    )
    return entries.annotate(place=ahead + 1)


def cancel_session(session: ClassSession) -> int:
    """The gym cancels a class: credits come back, nobody gets a strike."""
    from apps.notifications.services import notify

    with transaction.atomic():
        if not ClassSession.objects.filter(pk=session.pk, is_cancelled=False).update(
            is_cancelled=True
        ):
            return 0
        session.is_cancelled = True
        bookings = list(
            session.bookings.filter(status=ClassBooking.Status.BOOKED).select_related(
                "member__user", "session"
            )
        )
        people = [booking.member.user for booking in bookings]
        people += [
            entry.member.user
            for entry in session.waitlist.select_related("member__user")
        ]
        for booking in bookings:
            booking.status = ClassBooking.Status.CANCELLED
            booking.save(update_fields=["status", "updated_at"])
            if booking.used_credit:
                _return_credit(booking)
        _drop_reminders(bookings)
        session.waitlist.all().delete()
    for user in people:
        notify(
            user,
            "Class cancelled",
            f"{_describe(session)} will not take place. A used credit is back.",
            reverse("classes:schedule"),
            "BOOKING",
        )
    return len(bookings)


def mark_no_shows() -> int:
    """Close the bookings of finished classes. Returns how many were no-shows.

    A member who checked in at the branch around the class counts as there, even if the
    trainer never opened the roster. Online classes are left to the trainer.
    """
    from apps.attendance.models import CheckIn
    from apps.notifications.services import notify

    bookings = ClassBooking.objects.filter(
        status=ClassBooking.Status.BOOKED,
        session__ends_at__lt=timezone.now() - NO_SHOW_AFTER,
        session__is_online=False,
        session__is_cancelled=False,
    ).select_related("session__studio", "session__class_type", "member__user")
    missed = 0
    for booking in bookings:
        session = booking.session
        if CheckIn.objects.filter(
            member=booking.member,
            branch=session.studio.branch_id,
            checked_in_at__range=(session.starts_at - EARLY_ARRIVAL, session.ends_at),
        ).exists():
            booking.mark_attended()
            continue
        booking.status = ClassBooking.Status.NO_SHOW
        booking.save(update_fields=["status", "updated_at"])
        missed += 1
        cost = "The credit is used up."
        if not booking.used_credit:
            count = recent_strikes(booking.member).count()
            cost = f"This is strike {count}. {STRIKE_LIMIT} in 30 days pause booking."
        notify(
            booking.member.user,
            f"You missed {session.class_type.name}",
            f"{cost} Cancel in time next time, so somebody else can come.",
            reverse("classes:my_bookings"),
            "BOOKING",
        )
    return missed


def save_attendance(session: ClassSession, present_ids: set[int]) -> int:
    """Store the trainer's roster. Returns how many people were there."""
    if session.starts_at > timezone.now():
        raise ValidationError("You can mark attendance once the class has started.")
    bookings = session.bookings.exclude(status=ClassBooking.Status.CANCELLED)
    present = 0
    with transaction.atomic():
        for booking in bookings:
            if booking.pk in present_ids:
                booking.mark_attended()
                present += 1
            else:
                booking.status = ClassBooking.Status.NO_SHOW
                booking.save(update_fields=["status", "updated_at"])
    return present


# Facilities


def book_facility(slot: FacilitySlot, member) -> FacilityBooking:
    """Book a sauna, steam room, ice bath or massage chair slot."""
    with transaction.atomic():
        slot = (
            FacilitySlot.objects.select_for_update()
            .select_related("branch")
            .get(pk=slot.pk)
        )
        check_facility_booking(slot, member)
        return FacilityBooking.objects.create(slot=slot, member=member)


def check_facility_booking(slot: FacilitySlot, member) -> None:
    from apps.billing.services import membership_for

    if slot.starts_at <= timezone.now():
        raise ValidationError("This slot has already started. Choose a later one.")
    membership_for(member, slot.branch, timezone.localdate(slot.starts_at))
    booked = FacilityBooking.objects.filter(
        member=member, status=FacilityBooking.Status.BOOKED
    )
    if booked.filter(slot=slot).exists():
        raise ValidationError("You have already booked this slot.")
    if booked.filter(slot__starts_at=slot.starts_at).exists():
        raise ValidationError("You already have a slot at that time.")
    if not slot.spots_left():
        raise ValidationError("This slot is full. Choose another one.")


def cancel_facility_booking(booking: FacilityBooking) -> None:
    if booking.slot.starts_at <= timezone.now():
        raise ValidationError("This slot has already started.")
    booking.status = FacilityBooking.Status.CANCELLED
    booking.save(update_fields=["status", "updated_at"])


# Timetable and videos


def week_bounds(day) -> tuple[datetime, datetime]:
    """Monday 00:00 to the next Monday 00:00 around day."""
    monday = day - timedelta(days=day.weekday())
    start = timezone.make_aware(datetime.combine(monday, time.min))
    return start, start + timedelta(days=7)


def embed_url(url: str) -> str:
    """Player address of a YouTube or Vimeo link, or "" for any other site."""
    parts = urlparse(url)
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    pieces = [piece for piece in parts.path.split("/") if piece]
    video = ""
    if host == "youtu.be" and pieces:
        video = pieces[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        if pieces[:1] == ["watch"]:
            video = parse_qs(parts.query).get("v", [""])[0]
        elif len(pieces) > 1 and pieces[0] in ("embed", "shorts", "live"):
            video = pieces[1]
    elif host in ("vimeo.com", "player.vimeo.com") and pieces:
        number = pieces[-1]
        return f"https://player.vimeo.com/video/{number}" if number.isdigit() else ""
    if not video.replace("-", "").replace("_", "").isalnum():
        return ""
    return f"https://www.youtube-nocookie.com/embed/{video}"
