from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import Payment

from .models import ClientAssignment, Message, PTPackage, PTPurchase, PTSession

BLOCKING = (PTSession.Status.REQUESTED, PTSession.Status.CONFIRMED)
SLOT_STEP = timedelta(minutes=30)
REMINDER_BEFORE = timedelta(hours=2)
MANAGERS = ("BRANCH_MANAGER", "ADMIN")


# Buying


def package_quote(package: PTPackage) -> tuple[Decimal, Decimal]:
    """Price to pay and the GST inside it."""
    price = Decimal(package.price)
    before_gst = price / (1 + package.gst_percent / 100)
    return price, round(price - before_gst, 2)


def trainers_for(package: PTPackage, member=None):
    """Trainers who can deliver this package now."""
    from apps.trainers.models import TrainerProfile

    trainers = TrainerProfile.objects.filter(
        is_accepting_clients=True, user__is_active=True
    ).select_related("user", "branch")
    if package.trainer_id:
        return trainers.filter(pk=package.trainer_id)
    if member and member.branch_id and package.mode == "IN_PERSON":
        return trainers.filter(branch=member.branch_id)
    return trainers


def buy_package(member, package: PTPackage, trainer, *, method="UPI") -> PTPurchase:
    """Create the purchase with an open payment. Paying it calls activate_purchase."""
    from apps.billing.services import create_payment_order

    if not trainers_for(package).filter(pk=trainer.pk).exists():
        raise ValidationError("This trainer is not taking new clients right now.")
    price, gst = package_quote(package)
    with transaction.atomic():
        payment = create_payment_order(
            member,
            "PT",
            price,
            gst_amount=gst,
            method=method,
            branch=member.branch or trainer.branch,
        )
        return PTPurchase.objects.create(
            member=member, package=package, trainer=trainer, payment=payment
        )


def activate_purchase(purchase: PTPurchase) -> None:
    """Start a paid package: set its expiry and make the member a client."""
    from apps.notifications.services import notify

    if purchase.expires_on:
        return
    purchase.expires_on = timezone.localdate() + timedelta(
        days=purchase.package.validity_days
    )
    purchase.save(update_fields=["expires_on", "updated_at"])
    ClientAssignment.objects.get_or_create(
        trainer=purchase.trainer, member=purchase.member, is_active=True
    )
    notify(
        purchase.trainer.user,
        "New client",
        f"{purchase.member.user} bought {purchase.package.title}.",
        reverse("training:client_detail", args=[purchase.member_id]),
        "TRAINING",
    )


# Booking


def is_slot_available(trainer, starts_at: datetime, ends_at: datetime) -> bool:
    """Whether the trainer works then and has no session or class at that time."""
    return bool(_working_slot(trainer, starts_at, ends_at)) and not _is_busy(
        trainer, starts_at, ends_at
    )


def _working_slot(trainer, starts_at, ends_at):
    start, end = timezone.localtime(starts_at), timezone.localtime(ends_at)
    if starts_at >= ends_at or start.date() != end.date():
        return None
    return trainer.availability.filter(
        weekday=start.weekday(),
        start_time__lte=start.time(),
        end_time__gte=end.time(),
    ).first()


def _is_busy(trainer, starts_at, ends_at) -> bool:
    overlap = Q(starts_at__lt=ends_at, ends_at__gt=starts_at)
    return (
        trainer.pt_sessions.filter(overlap, status__in=BLOCKING).exists()
        or trainer.class_sessions.filter(overlap, is_cancelled=False).exists()
    )


def open_slots(purchase: PTPurchase, days: int = 14) -> list[datetime]:
    """Start times the member can still ask for, soonest first."""
    trainer, now = purchase.trainer, timezone.now()
    length = timedelta(minutes=purchase.package.session_minutes)
    first_day = timezone.localdate()
    last_day = min(first_day + timedelta(days=days), purchase.expires_on or date.max)
    window = Q(starts_at__lt=now + timedelta(days=days + 1), ends_at__gt=now)
    busy = [
        *trainer.pt_sessions.filter(window, status__in=BLOCKING).values_list(
            "starts_at", "ends_at"
        ),
        *trainer.class_sessions.filter(window, is_cancelled=False).values_list(
            "starts_at", "ends_at"
        ),
        *purchase.member.pt_sessions.filter(window, status__in=BLOCKING).values_list(
            "starts_at", "ends_at"
        ),
    ]
    hours = list(trainer.availability.all())
    slots = []
    for offset in range((last_day - first_day).days + 1):
        day = first_day + timedelta(days=offset)
        for working in hours:
            if working.weekday != day.weekday():
                continue
            start = timezone.make_aware(datetime.combine(day, working.start_time))
            close = timezone.make_aware(datetime.combine(day, working.end_time))
            while start + length <= close:
                if start > now and not any(
                    start < busy_end and start + length > busy_start
                    for busy_start, busy_end in busy
                ):
                    slots.append(start)
                start += SLOT_STEP
    return sorted(set(slots))


def sessions_to_book(purchase: PTPurchase) -> int:
    """Sessions left that are not already requested or confirmed."""
    waiting = purchase.sessions.filter(status__in=BLOCKING).count()
    return max(0, purchase.sessions_left() - waiting)


def check_booking(purchase: PTPurchase, starts_at: datetime) -> datetime:
    """The end time of a session at starts_at. Raises when it cannot be booked."""
    ends_at = starts_at + timedelta(minutes=purchase.package.session_minutes)
    if starts_at <= timezone.now():
        raise ValidationError("Choose a time in the future.")
    if not purchase.is_active():
        raise ValidationError("This package is not active any more.")
    if timezone.localdate(starts_at) > purchase.expires_on:
        raise ValidationError(
            f"This package ends on {purchase.expires_on:%d %b %Y}. Choose an earlier day."
        )
    if not sessions_to_book(purchase):
        raise ValidationError("Every session of this package is already booked.")
    if purchase.member.pt_sessions.filter(
        status__in=BLOCKING, starts_at__lt=ends_at, ends_at__gt=starts_at
    ).exists():
        raise ValidationError("You already have a session at that time.")
    if not is_slot_available(purchase.trainer, starts_at, ends_at):
        raise ValidationError(
            "The trainer is not free then. Choose one of the open times."
        )
    return ends_at


def book_pt_session(purchase: PTPurchase, starts_at: datetime) -> PTSession:
    """Request a session. Everything is checked again while the trainer is locked."""
    from apps.notifications.services import notify
    from apps.trainers.models import TrainerProfile

    with transaction.atomic():
        trainer = TrainerProfile.objects.select_for_update().get(pk=purchase.trainer_id)
        purchase.refresh_from_db()
        ends_at = check_booking(purchase, starts_at)
        slot = _working_slot(trainer, starts_at, ends_at)
        session = PTSession.objects.create(
            purchase=purchase,
            trainer=trainer,
            member=purchase.member,
            branch=slot.branch if purchase.package.mode == "IN_PERSON" else None,
            starts_at=starts_at,
            ends_at=ends_at,
            mode=purchase.package.mode,
        )
    notify(
        trainer.user,
        "Session requested",
        f"{purchase.member.user} asks for {_when(session)}.",
        reverse("training:sessions"),
        "TRAINING",
    )
    return session


def _when(session: PTSession) -> str:
    return f"{timezone.localtime(session.starts_at):%a %d %b, %I:%M %p}"


# Running sessions


def visible_sessions(user):
    """PT sessions this user may see: own, or the branch's for managers."""
    sessions = PTSession.objects.select_related(
        "member__user", "trainer__user", "branch", "purchase__package", "note"
    )
    if user.role == "MEMBER":
        return sessions.filter(member=user.member_profile)
    if user.role == "TRAINER":
        return sessions.filter(trainer=user.trainer_profile)
    if user.role == "ADMIN":
        return sessions
    if user.role == "BRANCH_MANAGER" and user.home_branch_id:
        return sessions.filter(trainer__branch=user.home_branch_id)
    return sessions.none()


def change_session(session: PTSession, action: str, user, meeting_link: str = ""):
    """Confirm, complete or cancel a session. Raises when that is not possible now."""
    from apps.notifications.services import notify

    if action != "cancel" and user.role == "MEMBER":
        raise ValidationError("Only the trainer can do this.")
    if action == "confirm":
        if session.starts_at <= timezone.now():
            raise ValidationError("This time has passed. Cancel the request instead.")
        if session.mode == "ONLINE" and not (meeting_link or session.meeting_link):
            raise ValidationError("Add the meeting link of the online session.")
        if not session.confirm():
            raise ValidationError("Only a requested session can be confirmed.")
        if meeting_link:
            session.meeting_link = meeting_link
            session.save(update_fields=["meeting_link", "updated_at"])
        send_session_reminders([session])
        title, done = "Session confirmed", "is confirmed"
    elif action == "complete":
        if session.starts_at > timezone.now():
            raise ValidationError("This session has not started yet.")
        with transaction.atomic():
            if not session.complete():
                raise ValidationError("Only a confirmed session can be completed.")
        title, done = "Session completed", "is done. You can rate it now"
    elif action == "cancel":
        if user.role == "MEMBER" and session.starts_at <= timezone.now():
            raise ValidationError("This session has already started.")
        if not session.cancel():
            raise ValidationError("This session cannot be cancelled any more.")
        _drop_reminders(session)
        title, done = "Session cancelled", "is cancelled"
    else:
        raise ValidationError("Choose confirm, complete or cancel.")

    people = {session.member.user, session.trainer.user} - {user}
    for person in people:
        other = (
            session.trainer if person == session.member.user else session.member.user
        )
        if action == "complete" and person == session.trainer.user:
            continue
        notify(
            person,
            title,
            f"Your session with {other} on {_when(session)} {done}.",
            reverse("training:sessions"),
            "TRAINING",
        )


def close_purchase(purchase: PTPurchase) -> None:
    """End a refunded package today: nothing can be booked, open sessions are off."""
    from apps.notifications.services import notify

    yesterday = timezone.localdate() - timedelta(days=1)
    if purchase.expires_on is None or purchase.expires_on > yesterday:
        purchase.expires_on = yesterday
        purchase.save(update_fields=["expires_on", "updated_at"])
    for session in purchase.sessions.filter(status__in=["REQUESTED", "CONFIRMED"]):
        if session.cancel():
            _drop_reminders(session)
            notify(
                session.trainer.user,
                "Session cancelled",
                f"The package of {session.member.user} was refunded. "
                f"{_when(session)} is free again.",
                reverse("training:sessions"),
                "TRAINING",
            )


def _reminder_key(session: PTSession, user) -> str:
    return f"pt:{session.pk}:{user.pk}"


def send_session_reminders(sessions=None) -> int:
    """Plan the "session in 2 hours" reminder for both people. Returns the sessions.

    Without sessions it covers everything confirmed for the next 24 hours. Calling it
    again never sends a reminder twice.
    """
    from apps.notifications.services import schedule_reminder

    now = timezone.now()
    if sessions is None:
        sessions = PTSession.objects.filter(
            status=PTSession.Status.CONFIRMED,
            starts_at__range=(now, now + timedelta(days=1)),
        ).select_related("member__user", "trainer__user")
    count = 0
    for session in sessions:
        send_at = session.starts_at - REMINDER_BEFORE
        if send_at <= now:
            continue
        member, trainer = session.member.user, session.trainer.user
        for user, other in ((member, trainer), (trainer, member)):
            schedule_reminder(
                user,
                "pt_session_soon",
                send_at,
                {
                    "title": "PT session in 2 hours",
                    "message": f"With {other}, {_when(session)}.",
                    "link": reverse("training:sessions"),
                },
                dedupe_key=_reminder_key(session, user),
            )
        count += 1
    return count


def _drop_reminders(session: PTSession) -> None:
    from apps.notifications.models import Reminder

    users = (session.member.user, session.trainer.user)
    Reminder.objects.filter(
        dedupe_key__in=[_reminder_key(session, user) for user in users], sent=False
    ).delete()


def trainer_earnings(trainer, start: date, end: date) -> Decimal:
    """Value of the PT sessions completed from start to end (both days), before GST."""
    sessions = trainer.pt_sessions.filter(
        status=PTSession.Status.COMPLETED, starts_at__date__range=(start, end)
    ).select_related("purchase__package")
    total = Decimal(0)
    for session in sessions:
        package = session.purchase.package
        price, gst = package_quote(package)
        total += (price - gst) / package.sessions_count
    return round(total, 2)


# Clients


def clients_for(user):
    """Members this user coaches; managers see the clients of their branch's trainers."""
    from apps.members.models import MemberProfile

    assigned = ClientAssignment.objects.filter(is_active=True)
    bought = PTPurchase.objects.filter(payment__status__in=Payment.MONEY_IN)
    if user.role == "TRAINER":
        assigned = assigned.filter(trainer=user.trainer_profile)
        bought = bought.filter(trainer=user.trainer_profile)
    elif user.role == "BRANCH_MANAGER" and user.home_branch_id:
        assigned = assigned.filter(trainer__branch=user.home_branch_id)
        bought = bought.filter(trainer__branch=user.home_branch_id)
    elif user.role != "ADMIN":
        return MemberProfile.objects.none()
    return MemberProfile.objects.filter(
        Q(pk__in=assigned.values("member")) | Q(pk__in=bought.values("member"))
    ).select_related("user", "branch")


def trainers_of(member):
    """Trainers who are assigned to the member or sold them a package."""
    from apps.trainers.models import TrainerProfile

    return TrainerProfile.objects.filter(
        Q(
            pk__in=member.trainer_assignments.filter(is_active=True).values("trainer"),
        )
        | Q(
            pk__in=member.pt_purchases.filter(
                payment__status__in=Payment.MONEY_IN
            ).values("trainer"),
        )
    ).select_related("user")


def assign_plans(trainer, member, program, meal_plan) -> ClientAssignment:
    """Give a client a program and a meal plan. The program starts today."""
    from apps.notifications.services import notify
    from apps.programs.models import ProgramEnrollment

    with transaction.atomic():
        before = ClientAssignment.objects.select_for_update().filter(
            trainer=trainer, member=member, is_active=True
        )
        old_program = {item.program_id for item in before}
        before.update(is_active=False)
        assignment = ClientAssignment.objects.create(
            trainer=trainer, member=member, program=program, meal_plan=meal_plan
        )
        if program and program.pk not in old_program:
            member.enrollments.filter(is_active=True).update(is_active=False)
            ProgramEnrollment.objects.create(member=member, program=program)
    given = " and ".join(str(item) for item in (program, meal_plan) if item)
    notify(
        member.user,
        "Your trainer updated your plan",
        f"{trainer} gave you {given}.",
        reverse("training:sessions"),
        "TRAINING",
    )
    return assignment


# Messages


def contacts_for(user):
    """People this user may write to: a member's trainers, a trainer's clients."""
    from django.contrib.auth import get_user_model

    users = get_user_model().objects.filter(is_active=True)
    if user.role == "MEMBER":
        return users.filter(
            trainer_profile__in=trainers_of(user.member_profile)
        ).select_related("trainer_profile")
    if user.role == "TRAINER":
        return users.filter(member_profile__in=clients_for(user)).select_related(
            "member_profile"
        )
    return users.none()


def conversations_for(user):
    """Contacts with their last message and unread count, latest first."""
    between = Message.objects.filter(
        Q(sender=user, recipient=OuterRef("pk"))
        | Q(sender=OuterRef("pk"), recipient=user)
    ).order_by("-created_at")
    unread = (
        Message.objects.filter(sender=OuterRef("pk"), recipient=user, is_read=False)
        .order_by()
        .values("sender")
        .annotate(total=Count("pk"))
        .values("total")
    )
    return (
        contacts_for(user)
        .annotate(
            last_text=Subquery(between.values("text")[:1]),
            last_at=Subquery(between.values("created_at")[:1]),
            unread=Subquery(unread),
        )
        .order_by("-last_at", "first_name")
    )


def conversation(user, other):
    return Message.objects.filter(
        Q(sender=user, recipient=other) | Q(sender=other, recipient=user)
    )


def send_message(sender, recipient, message: Message) -> Message:
    """Save a message. Only the first unread one makes a notification."""
    from apps.notifications.services import notify

    is_first = not Message.objects.filter(
        sender=sender, recipient=recipient, is_read=False
    ).exists()
    message.sender, message.recipient = sender, recipient
    message.save()
    if is_first:
        notify(
            recipient,
            f"New message from {sender}",
            message.text[:140] or "They sent you a file.",
            reverse("training:conversation", args=[sender.pk]),
            "TRAINING",
        )
    return message


# Weekly check-ins


def week_start(day: date | None = None) -> date:
    day = day or timezone.localdate()
    return day - timedelta(days=day.weekday())
