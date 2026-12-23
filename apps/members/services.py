"""Member profile and dashboard: business logic."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import OuterRef, ProtectedError, Q, QuerySet, Subquery
from django.utils import timezone

from apps.core.utils import delete_file_later

from .models import FitnessGoal, HealthDeclaration, MemberNote, MemberProfile

DECLARATION_VALID_DAYS = 365
ENDING_SOON_DAYS = 14

# Never part of a data download: secrets, and fields only the software uses.
HIDDEN_FIELDS = {"password", "pin_hash", "qr_token", "client_id", "dedupe_key"}

# Kept without the person's details when an account is deleted: accounts, tax and
# attendance records.
KEPT_MODELS = {
    "billing.Subscription",
    "training.PTPurchase",
    "training.PTSession",
    "classes.ClassBooking",
    "classes.FacilityBooking",
    "attendance.CheckIn",
    "trainers.TrainerReview",
    "trainers.TrainerProfile",
    "members.MemberProfile",
    "administration.StaffShift",
    "admin.LogEntry",
}

# Rows one step further away: model label to its path to the member.
CHILD_MODELS = {
    "workouts.SetLog": "session__member",
    "progress.HabitLog": "habit__member",
    "assessments.RehabExercise": "plan__member",
    "training.SessionNote": "session__member",
    "billing.Invoice": "payment__member",
    "store.OrderItem": "order__member",
}


def generate_qr_svg(text: str) -> str:
    """The text as a QR code: black on white, so scanners read it in both themes."""
    import qrcode
    from qrcode.image.svg import SvgPathFillImage

    image = qrcode.make(text, image_factory=SvgPathFillImage)
    return image.to_string(encoding="unicode")


# Dashboard


def build_dashboard(member: MemberProfile) -> dict:
    """Everything the member dashboard shows. Every block works for a new member."""
    from apps.administration.services import live_announcements

    membership = membership_summary(member)
    goals = goals_with_progress(member)
    declaration = current_declaration(member)
    steps = setup_steps(member, membership, goals, declaration)
    return {
        "membership": membership,
        "workout": workout_summary(member),
        "next_class": next_class(member),
        "appointments": upcoming_appointments(member),
        "streak": streak_summary(member),
        "crowd": crowd_summary(member),
        "goals": goals[:3],
        "announcements": live_announcements(member.user)[:3],
        "declaration": declaration,
        "steps": steps,
        "next_step": next((step for step in steps if not step["done"]), None),
    }


def setup_steps(member, membership: dict, goals: list, declaration) -> list[dict]:
    """What a new member still has to do. Empty once everything is done."""
    joined = membership["state"] in ("active", "frozen", "upcoming")
    steps = [
        {
            "title": "Choose your home branch",
            "text": "It decides the crowd level, news and classes you see here.",
            "action": "Choose branch",
            "url": "members:profile_edit",
            "done": member.branch_id is not None,
        },
        {
            "title": "Sign the health declaration",
            "text": "Yes or no questions, so your coach knows what to avoid.",
            "action": "Start the declaration",
            "url": "members:health",
            "done": declaration is not None or has_paper_declaration(member),
        },
        {
            "title": "Pick a membership",
            "text": "Compare the plans and pay online.",
            "action": "See plans",
            "url": "billing:plans",
            "done": joined,
        },
        {
            "title": "Set your first goal",
            "text": "A number and a date. This page then shows how far you are.",
            "action": "Set a goal",
            "url": "members:goal_create",
            "done": bool(goals),
        },
    ]
    if member.user.is_minor():
        guardian = getattr(member, "guardian", None)
        steps.insert(
            0,
            {
                "title": "Bring a parent to the front desk",
                "text": "We check their identity card once. Then you can train and buy.",
                "action": "What we need",
                "url": "members:guardian",
                "done": guardian is not None and guardian.is_confirmed(),
            },
        )
    return [] if all(step["done"] for step in steps) else steps


def membership_summary(member: MemberProfile) -> dict:
    """The membership to show: state is active, frozen, upcoming, pending, ended or none."""
    today = timezone.localdate()
    current = member.active_subscription()
    if current:
        days = current.days_left()
        length = max(1, (current.end_date - current.start_date).days)
        renewed = member.subscriptions.filter(
            status="ACTIVE", start_date__gt=today
        ).exists()
        return {
            "state": "frozen" if current.is_frozen_today() else "active",
            "subscription": current,
            "days": str(days),
            "percent": min(100, round(days * 100 / length)),
            "ending": days <= ENDING_SOON_DAYS and not renewed,
        }
    subscriptions = member.subscriptions.select_related("plan")
    for state, candidates in (
        (
            "upcoming",
            subscriptions.filter(status="ACTIVE", start_date__gt=today).order_by(
                "start_date"
            ),
        ),
        ("pending", subscriptions.filter(status="PENDING").order_by("-created_at")),
        ("ended", subscriptions.filter(status__in=["ACTIVE", "EXPIRED", "CANCELLED"])),
    ):
        subscription = candidates.first()
        if subscription:
            return {"state": state, "subscription": subscription}
    return {"state": "none", "subscription": None}


def workout_summary(member: MemberProfile) -> dict:
    """Today's training. state: running, done, workout, rest, starts, finished, none."""
    from apps.programs.services import day_plan

    now, today = timezone.now(), timezone.localdate()
    sessions = member.workout_sessions
    running = sessions.filter(
        ended_at__isnull=True, started_at__gte=now - timedelta(hours=12)
    ).first()
    if running:
        return {"state": "running", "session": running}
    done = sessions.filter(ended_at__isnull=False, started_at__date=today).first()
    if done:
        return {"state": "done", "session": done, "volume": done.total_volume()}

    enrollment = (
        member.enrollments.filter(is_active=True).select_related("program").first()
    )
    if enrollment is None:
        return {"state": "none"}
    summary = {"enrollment": enrollment, "program": enrollment.program}
    if enrollment.start_date > today:
        return {"state": "starts", **summary}
    if (today - enrollment.start_date).days >= enrollment.program.duration_weeks * 7:
        return {"state": "finished", **summary}
    day = enrollment.today_workout()
    if day is None:
        return {
            "state": "rest",
            "next_day": next_training_date(enrollment),
            **summary,
        }
    plan = day_plan(day, member)
    return {
        "state": "workout",
        "day": day,
        "plan": plan[:5],
        "more": max(0, len(plan) - 5),
        "total_sets": sum(line["item"].sets for line in plan),
        "has_swaps": any(line["replaces"] for line in plan),
        **summary,
    }


def next_training_date(enrollment):
    """The next training day after today, or None when the program ends before it."""
    today = timezone.localdate()
    per_week = enrollment.program.days_per_week
    positions = {number * 7 // per_week for number in range(per_week)}
    passed = (today - enrollment.start_date).days
    for day in range(passed + 1, enrollment.program.duration_weeks * 7):
        if day % 7 in positions:
            return enrollment.start_date + timedelta(days=day)
    return None


def next_class(member: MemberProfile):
    """The next booked class that has not ended, or None."""
    return (
        member.class_bookings.filter(
            status="BOOKED",
            session__is_cancelled=False,
            session__ends_at__gt=timezone.now(),
        )
        .select_related(
            "session__class_type", "session__studio__branch", "session__trainer__user"
        )
        .order_by("session__starts_at")
        .first()
    )


def upcoming_appointments(member: MemberProfile, limit: int = 2) -> list[dict]:
    """Personal training and recovery slots that are still to come."""
    now = timezone.now()
    items = [
        {
            "title": f"Personal training with {session.trainer}",
            "starts_at": session.starts_at,
            "note": "" if session.status == "CONFIRMED" else "Waiting for your trainer",
            "url": "training:sessions",
        }
        for session in member.pt_sessions.filter(
            status__in=["REQUESTED", "CONFIRMED"], ends_at__gt=now
        ).select_related("trainer__user")[:limit]
    ]
    items += [
        {
            "title": booking.slot.get_facility_type_display(),
            "starts_at": booking.slot.starts_at,
            "note": "",
            "url": "classes:facilities",
        }
        for booking in member.facility_bookings.filter(
            status="BOOKED", slot__starts_at__gt=now
        )
        .select_related("slot")
        .order_by("slot__starts_at")[:limit]
    ]
    return sorted(items, key=lambda item: item["starts_at"])[:limit]


def streak_summary(member: MemberProfile) -> dict:
    """Streak length and the days of this week (Monday first) with a visit or workout."""
    from apps.community.models import Streak

    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    active = set(
        member.checkins.filter(checked_in_at__date__gte=monday).values_list(
            "checked_in_at__date", flat=True
        )
    ) | set(
        member.workout_sessions.filter(
            ended_at__isnull=False, started_at__date__gte=monday
        ).values_list("started_at__date", flat=True)
    )
    streak = Streak.objects.filter(member=member).first()
    week = [monday + timedelta(days=offset) for offset in range(7)]
    return {
        "days": streak.live_count() if streak else 0,
        "longest": streak.longest if streak else 0,
        "active_days": len(active),
        "week": [
            {"date": day, "active": day in active, "is_today": day == today}
            for day in week
        ],
    }


def crowd_summary(member: MemberProfile) -> dict | None:
    """How full the home branch is now; None while no branch is chosen."""
    from apps.attendance.services import current_occupancy

    if member.branch is None:
        return None
    return {
        "branch": member.branch,
        "is_open": member.branch.is_open_now(),
        **current_occupancy(member.branch),
    }


# Goals and health


def goals_with_progress(
    member: MemberProfile, include_achieved: bool = False
) -> list[FitnessGoal]:
    """Goals with their current value filled in from what the member logged.

    Weight and body fat come from measurements, visits from check-ins. Lifts and
    other goals keep the value the member typed.
    """
    goals = list(
        member.goals.all() if include_achieved else member.goals.filter(achieved=False)
    )
    if not goals:
        return []
    today = timezone.localdate()
    types = {goal.goal_type for goal in goals}
    first_day = min(timezone.localdate(goal.created_at) for goal in goals)
    measured = {}
    for goal_type, field in (("WEIGHT", "weight_kg"), ("BODY_FAT", "body_fat_percent")):
        if goal_type in types:
            measured[goal_type] = (
                member.measurements.filter(**{f"{field}__isnull": False})
                .order_by("-date")
                .values_list("date", field)
                .first()
            )
    visits = set()
    if "VISITS" in types:
        visits = set(
            member.checkins.filter(checked_in_at__date__gte=first_day).values_list(
                "checked_in_at__date", flat=True
            )
        )
    for goal in goals:
        created = timezone.localdate(goal.created_at)
        goal.is_manual = goal.goal_type in ("LIFT", "OTHER")
        if goal.goal_type == "VISITS":
            goal.current_value = goal.start_value + sum(
                day >= created for day in visits
            )
        elif measured.get(goal.goal_type):
            day, value = measured[goal.goal_type]
            if day >= created:
                goal.current_value = value
        if goal.current_value is None:
            goal.current_value = goal.start_value
        goal.percent = goal.progress_percent()
        goal.days_left = max(0, (goal.target_date - today).days)
        goal.is_late = not goal.achieved and goal.target_date < today
    return goals


def has_paper_declaration(member: MemberProfile) -> bool:
    """Signed at the front desk, by somebody who wants no health answers on the site."""
    since = timezone.localdate() - timedelta(days=DECLARATION_VALID_DAYS)
    return bool(member.paper_declaration_on and member.paper_declaration_on >= since)


def check_guardian(member: MemberProfile) -> None:
    """Raises when a member under 18 still needs the visit of a parent."""
    if not member.user.is_minor():
        return
    guardian = getattr(member, "guardian", None)
    if guardian is None or not guardian.is_confirmed():
        raise ValidationError(
            "Members under 18 need a parent. Please come to the front desk together, "
            "with an identity card of the parent."
        )


def forget_health(member: MemberProfile) -> None:
    """The member withdrew the consent, so the answers go."""
    member.health_declarations.all().delete()
    member.medical_notes = ""
    member.save(update_fields=["medical_notes", "updated_at"])


def current_declaration(member: MemberProfile) -> HealthDeclaration | None:
    """The newest health declaration, if it was signed within the last year."""
    since = timezone.now() - timedelta(days=DECLARATION_VALID_DAYS)
    return member.health_declarations.filter(signed_at__gte=since).first()


def save_profile(member: MemberProfile, *, date_of_birth, gender: str) -> MemberProfile:
    """Save the profile, the shared user fields, and a new weight as a measurement."""
    from apps.progress.models import BodyMeasurement

    with transaction.atomic():
        old_weight = (
            MemberProfile.objects.filter(pk=member.pk)
            .values_list("weight_kg", flat=True)
            .first()
        )
        member.save()
        user = member.user
        user.date_of_birth = date_of_birth
        user.gender = gender
        user.home_branch = member.branch
        user.save(update_fields=["date_of_birth", "gender", "home_branch"])
        if member.weight_kg and member.weight_kg != old_weight:
            BodyMeasurement.objects.update_or_create(
                member=member,
                date=timezone.localdate(),
                defaults={"weight_kg": member.weight_kg},
            )
    return member


# Staff list


def with_staff_columns(queryset: QuerySet) -> QuerySet:
    """Adds plan_name, membership_end, last_visit and needs_clearance to each member."""
    from apps.attendance.models import CheckIn
    from apps.billing.models import Subscription

    today = timezone.localdate()
    running = Subscription.objects.filter(
        member=OuterRef("pk"),
        status__in=["ACTIVE", "FROZEN"],
        start_date__lte=today,
        end_date__gte=today,
    ).order_by("-end_date")
    return queryset.annotate(
        plan_name=Subquery(running.values("plan__name")[:1]),
        membership_end=Subquery(running.values("end_date")[:1]),
        last_visit=Subquery(
            CheckIn.objects.filter(member=OuterRef("pk"))
            .order_by("-checked_in_at")
            .values("checked_in_at")[:1]
        ),
        needs_clearance=Subquery(
            HealthDeclaration.objects.filter(member=OuterRef("pk"))
            .order_by("-signed_at")
            .values("has_risk")[:1]
        ),
    )


# Data download and account deletion


def _person_relations(model) -> list:
    """Every foreign key and one-to-one in the project that points at model."""
    return [
        field
        for field in model._meta.get_fields(include_hidden=True)
        if field.auto_created and (field.one_to_many or field.one_to_one)
    ]


def _export_rows(queryset: QuerySet, skip: str = "") -> list[dict]:
    """Rows as readable dictionaries: linked rows by name, choices by their label."""
    fields = [
        field
        for field in queryset.model._meta.concrete_fields
        if field.name not in HIDDEN_FIELDS | {skip}
    ]
    rows, names = list(queryset), {}
    for field in fields:
        if field.is_relation:
            ids = {getattr(row, field.attname) for row in rows} - {None}
            linked = field.related_model._base_manager.select_related().in_bulk(ids)
            names[field.name] = {pk: str(item) for pk, item in linked.items()}

    def value(row, field):
        if field.is_relation:
            return names[field.name].get(getattr(row, field.attname))
        if field.choices:
            return getattr(row, f"get_{field.name}_display")()
        if isinstance(field, models.FileField):
            return getattr(row, field.name).name
        return getattr(row, field.name)

    return [{field.name: value(row, field) for field in fields} for row in rows]


def export_member_data(member: MemberProfile) -> dict:
    """All the data the gym holds about a member, ready for JSON.

    Private staff notes, passwords and codes are left out.
    """
    from django.apps import apps as registry

    from apps.enquiries.models import Enquiry
    from apps.tours.models import TourBooking

    user = member.user
    data = {
        "exported_at": timezone.localtime().isoformat(),
        "account": _export_rows(type(user).objects.filter(pk=user.pk))[0],
        "profile": _export_rows(MemberProfile.objects.filter(pk=member.pk), "user")[0],
    }
    left_out = {MemberNote, MemberProfile, type(user)}
    left_out.add(registry.get_model("accounts.EmailVerificationToken"))
    left_out.add(registry.get_model("accounts.LoginCode"))
    left_out.add(registry.get_model("accounts.RecoveryCode"))
    left_out.add(registry.get_model("accounts.TwoFactorDevice"))
    left_out.add(registry.get_model("attendance.AccessPIN"))

    def add(queryset, skip="", suffix=""):
        rows = _export_rows(queryset, skip)
        if rows:
            name = str(queryset.model._meta.verbose_name_plural) + suffix
            data.setdefault(name.replace(" ", "_").replace("-", "_").lower(), rows)

    for person in (member, user):
        seen = set()
        for relation in _person_relations(type(person)):
            model, link = relation.related_model, relation.field.name
            if model in left_out or model._meta.auto_created:
                continue
            suffix = f" by {link}" if model in seen else ""
            seen.add(model)
            add(model._base_manager.filter(**{link: person}), link, suffix)
    for label, path in CHILD_MODELS.items():
        add(registry.get_model(label).objects.filter(**{path: member}))
    add(Enquiry.objects.filter(email__iexact=user.email))
    add(TourBooking.objects.filter(email__iexact=user.email))
    return data


def _delete_rows(queryset: QuerySet) -> None:
    """Delete rows, and their uploaded files once the transaction is safe."""
    file_fields = [
        field
        for field in queryset.model._meta.concrete_fields
        if isinstance(field, models.FileField)
    ]
    for field in file_fields:
        for name in queryset.exclude(**{field.name: ""}).values_list(
            field.name, flat=True
        ):
            delete_file_later(field.storage, name)
    try:
        with transaction.atomic():
            queryset.delete()
    except ProtectedError:
        # Someone else still uses a row, for example a custom exercise in their log.
        for row in queryset:
            try:
                with transaction.atomic():
                    row.delete()
            except ProtectedError:
                continue


def _cancel_what_is_ahead(member: MemberProfile) -> None:
    """End memberships and free every future booking, so others can take the place."""
    from apps.classes.services import cancel_booking
    from apps.training.services import change_session

    now = timezone.now()
    for subscription in member.subscriptions.filter(
        status__in=["PENDING", "ACTIVE", "FROZEN"]
    ):
        subscription.cancel("Account deleted by the member")
    for booking in member.class_bookings.filter(
        status="BOOKED", session__starts_at__gt=now
    ).select_related("session"):
        cancel_booking(booking)
    for session in member.pt_sessions.filter(
        status__in=["REQUESTED", "CONFIRMED"], starts_at__gt=now
    ).select_related("trainer__user", "member__user"):
        change_session(session, "cancel", member.user)
    member.facility_bookings.filter(status="BOOKED", slot__starts_at__gt=now).update(
        status="CANCELLED"
    )


def anonymise_member(member: MemberProfile) -> None:
    """Close an account: remove the personal data, block the login, keep the invoices.

    Whatever exists only because of the person is deleted. Payments, invoices,
    memberships, bookings and visits stay for the books, without a name.
    """
    from django.apps import apps as registry

    from .models import new_qr_token, new_referral_code

    user = member.user
    email, phone = user.email, user.phone
    with transaction.atomic():
        _cancel_what_is_ahead(member)
        for person in (member, user):
            for relation in _person_relations(type(person)):
                model = relation.related_model
                if (
                    getattr(relation, "on_delete", None) is not models.CASCADE
                    or model._meta.label in KEPT_MODELS
                ):
                    continue
                _delete_rows(
                    model._base_manager.filter(**{relation.field.name: person})
                )
        registry.get_model("training.SessionNote").objects.filter(
            session__member=member
        ).delete()
        member.trainer_reviews.update(comment="")
        member.orders.update(address="", pincode="")
        _forget_visitor(email, phone)

        for field in ("height_cm", "weight_kg", "paper_declaration_on"):
            setattr(member, field, None)
        for field in (
            "medical_notes",
            "emergency_name",
            "emergency_phone",
            "company_name",
            "company_gstin",
        ):
            setattr(member, field, "")
        member.qr_token, member.referral_code = new_qr_token(), new_referral_code()
        member.has_card, member.code_version = False, member.code_version + 1
        member.save()

        delete_file_later(user.avatar.storage, user.avatar.name)
        user.avatar = ""
        user.email = f"deleted-{user.pk}@deleted.invalid"
        user.first_name, user.last_name = "Deleted", "member"
        user.phone = user.gender = ""
        user.date_of_birth = None
        user.is_active = False
        user.set_unusable_password()
        user.save()


def _forget_visitor(email: str, phone: str) -> None:
    """Blank the enquiries and tour bookings the person made with this contact."""
    from apps.blog.models import NewsletterSubscriber
    from apps.core.models import ConsentRecord
    from apps.enquiries.models import Enquiry
    from apps.tours.models import TourBooking

    mine = Q(email__iexact=email)
    digits = "".join(char for char in phone if char.isdigit())[-10:]
    if len(digits) == 10:
        mine |= Q(phone__endswith=digits)
    blank = {"name": "Deleted visitor", "phone": "", "email": ""}
    Enquiry.objects.filter(mine).update(**blank, message="", ip_address=None)
    TourBooking.objects.filter(mine).update(**blank, notes="")
    NewsletterSubscriber.objects.filter(email__iexact=email).delete()
    ConsentRecord.objects.filter(email__iexact=email).delete()
