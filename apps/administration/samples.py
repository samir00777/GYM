"""Clear the data of seed_demo, and members to try the admin panel with.

What describes the gym stays when the sample data goes: branches, plans, the timetable,
trainers, machines, exercises, articles and the shop. People, sales and activity go.
"""

import secrets
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from random import Random

from django.apps import apps
from django.db import models, transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import User
from apps.attendance.demo import add_snapshots, add_visits
from apps.billing.demo import monthly_until, record_sale, sell_plan
from apps.billing.models import (
    ClassPack,
    Coupon,
    CreditNote,
    CreditWallet,
    Invoice,
    MembershipPlan,
    Payment,
    Refund,
    Subscription,
    add_months,
)
from apps.billing.services import quote_pack
from apps.core.models import Branch, Testimonial
from apps.store.models import GiftCard, Order

from .demo import ANNOUNCEMENTS
from .models import Announcement, AuditLog, MaintenanceTicket, StaffShift
from .services import SAMPLE_DOMAIN, TEST_DOMAIN, log_action

# Letters and digits that nobody mixes up when they type them from a list.
PASSWORD_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"

FIRST_NAMES = {
    "F": (
        "Aarti Bhavna Charu Deepika Esha Garima Heena Ira Jyoti Komal Lata Mansi Neha "
        "Ojasvi Pallavi Rhea Shreya Tanvi Urvi Vidya Yamini Zoya Aditi Diya Juhi Nisha "
        "Pooja Ritika Simran Trisha"
    ).split(),
    "M": (
        "Abhinav Bharat Chirag Darshan Eshan Faisal Gaurav Harsh Imran Jatin Kunal "
        "Lokesh Manish Naveen Omkar Pranav Rajat Sahil Tarun Uday Varun Yash Zubin Akash "
        "Hemant Mohit Nitin Parth Siddharth Vivek"
    ).split(),
}
LAST_NAMES = (
    "Agarwal Bansal Chopra Desai Dutta Fernandes Ghosh Hegde Iyengar Jain Kamath Lobo "
    "Mishra Naidu Oberoi Patil Qureshi Rathore Saxena Thakur"
).split()
GOALS = ("BUILD_MUSCLE", "LOSE_FAT", "GET_FIT", "GAIN_STRENGTH")
LEVELS = ("BEGINNER", "INTERMEDIATE", "ADVANCED")

# The ten members of a branch: plan and what is special about them. A branch with more
# starts again at the top.
MONTHLY, QUARTERLY, STUDENT = "classic-monthly", "pro-quarterly", "student-half-year"
ANNUAL, COUPLE, ELITE = "pro-annual", "couple-annual", "elite-annual"
PATTERN = (
    (MONTHLY, "renews every month"),
    (QUARTERLY, "renewed once"),
    (STUDENT, "running"),
    (ANNUAL, "running"),
    (COUPLE, "pays for two"),
    (COUPLE, "partner"),
    (ELITE, "running"),
    (MONTHLY, "ends this week"),
    (QUARTERLY, "not renewed"),
    (None, "changes from branch to branch"),
)
LAST_OF_BRANCH = (
    (ANNUAL, "frozen"),
    (MONTHLY, "joined today"),
    (ELITE, "frozen"),
    (QUARTERLY, "cancelled"),
    (ANNUAL, "has not paid yet"),
    (ELITE, "joined today"),
)


def _file_names() -> dict:
    """Every uploaded file that a row of the database names, with its storage."""
    names = {}
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if isinstance(field, models.FileField):
                rows = model._base_manager.exclude(**{field.name: ""})
                for name in rows.values_list(field.name, flat=True):
                    if name:
                        names[name] = field.storage
    return names


def _delete_unused(files: dict) -> None:
    """After the rows are gone, delete the files that no row names any more."""
    still_used = _file_names()
    for name, storage in files.items():
        if name not in still_used:
            transaction.on_commit(
                lambda storage=storage, name=name: storage.delete(name)
            )


@contextmanager
def _one_change(action: str, table: str, details: dict):
    """One transaction and one line in the change log instead of hundreds."""
    with transaction.atomic():
        newest = AuditLog.objects.order_by("-pk").values_list("pk", flat=True).first()
        yield
        AuditLog.objects.filter(pk__gt=newest or 0).delete()
        log_action(
            action, table, changes={key: [None, row] for key, row in details.items()}
        )


def _forget_changes_of(rows: dict) -> None:
    """The change log of deleted sample rows says nothing about the gym."""
    for table, keys in rows.items():
        AuditLog.objects.filter(model_name=table, object_id__in=map(str, keys)).delete()


def _delete_people(people) -> dict:
    """Accounts with everything that is about them, and their sales."""
    people = list(people.values_list("pk", flat=True))
    payments = list(
        Payment.objects.filter(
            Q(member__user__in=people) | Q(gift_card__purchaser__in=people)
        ).values_list("pk", flat=True)
    )
    subscriptions = Subscription.objects.filter(member__user__in=people)
    gone = {
        "User": people,
        "Payment": payments,
        "Subscription": list(subscriptions.values_list("pk", flat=True)),
    }
    GiftCard.objects.filter(Q(purchaser__in=people) | Q(payment__in=payments)).delete()
    Order.objects.filter(Q(member__user__in=people) | Q(payment__in=payments)).delete()
    _delete_tickets(people)
    CreditNote.objects.filter(invoice__payment__in=payments).delete()
    Refund.objects.filter(payment__in=payments).delete()
    Invoice.objects.filter(payment__in=payments).delete()
    User.objects.filter(pk__in=people).delete()
    Payment.objects.filter(pk__in=payments).delete()
    for coupon in Coupon.objects.annotate(
        paid=Count("payments", filter=Q(payments__paid_at__isnull=False))
    ):
        if coupon.used_count != coupon.paid:
            Coupon.objects.filter(pk=coupon.pk).update(used_count=coupon.paid)
    _forget_changes_of(gone)
    return {
        "accounts": len(people),
        "sales": len(payments),
        "memberships": len(gone["Subscription"]),
    }


def _delete_tickets(people) -> None:
    """What these people reported as broken; the machine is in use again."""
    for ticket in MaintenanceTicket.objects.filter(reported_by__in=people):
        ticket.resolve()
        ticket.delete()


def _delete_visitors() -> int:
    """Enquiries, tour bookings and newsletter addresses of people who do not exist."""
    sample = Q(email__iendswith=SAMPLE_DOMAIN)
    enquiries = apps.get_model("enquiries.Enquiry").objects.filter(sample)
    count = enquiries.count()
    apps.get_model("tours.TourBooking").objects.filter(sample).delete()
    enquiries.delete()
    apps.get_model("blog.NewsletterSubscriber").objects.filter(sample).delete()
    return count


def clear_samples() -> dict:
    """Take out the people, sales and activity of seed_demo; says how much went.

    The sample trainers stay with their pages, because the timetable and the articles
    need them. Raises ValueError when no other account could open the panel afterwards.
    """
    samples = User.objects.filter(email__iendswith=SAMPLE_DOMAIN)
    trainers = samples.filter(role=User.Role.TRAINER)
    people = samples.exclude(role=User.Role.TRAINER)
    others = User.objects.filter(role=User.Role.ADMIN, is_active=True)
    if not others.exclude(pk__in=people).exists():
        raise ValueError("Make your own admin first: manage.py createsuperuser")

    files, done = _file_names(), {}
    with _one_change("DELETE", "Sample data", done):
        done.update(_delete_people(people))
        done["enquiries"] = _delete_visitors()
        for label, path in (
            ("community.Post", "author"),
            ("notifications.Notification", "user"),
            ("notifications.Reminder", "user"),
            ("training.Message", "sender"),
        ):
            apps.get_model(label).objects.filter(**{f"{path}__in": trainers}).delete()
        StaffShift.objects.filter(staff__in=trainers).delete()
        _delete_tickets(trainers)
        titles = [row[0] for row in ANNOUNCEMENTS]
        Announcement.objects.filter(title__in=titles).delete()
        Testimonial.objects.filter(name="Sample story").delete()
        # The counts of an hour were made from the visits of the sample members.
        apps.get_model("attendance.OccupancySnapshot").objects.all().delete()
        _delete_unused(files)
    return done


def remove_test_members() -> dict:
    """Take out everything that add_test_members() made."""
    done = {}
    with _one_change("DELETE", "Test members", done):
        done.update(_delete_people(User.objects.filter(email__iendswith=TEST_DOMAIN)))
    return done


def count_people(before: datetime) -> dict:
    """What is in the database, only as numbers: a look before clear_members()."""
    members = User.objects.filter(role=User.Role.MEMBER)
    old = members.filter(date_joined__lt=before)
    payments = Payment.objects.filter(member__user__in=old, paid_at__isnull=False)
    return {
        "members to delete": old.count(),
        "newer members": members.exclude(pk__in=old).count(),
        "trainers": User.objects.filter(role=User.Role.TRAINER).count(),
        "admins": User.objects.filter(role=User.Role.ADMIN).count(),
        "other staff": User.objects.exclude(
            role__in=(User.Role.MEMBER, User.Role.TRAINER, User.Role.ADMIN)
        ).count(),
        "paid sales": payments.count(),
        "paid with real money": payments.filter(gateway="razorpay").count(),
        **{
            label: apps.get_model(label).objects.count()
            for label in (
                "core.ContactMessage",
                "enquiries.Enquiry",
                "tours.TourBooking",
                "blog.NewsletterSubscriber",
            )
        },
    }


def clear_members(before: datetime) -> dict:
    """Delete every member who joined before this moment, with sales and activity.

    The team, the trainers and what describes the gym stay. This cannot be undone.
    """
    files, done = _file_names(), {}
    with _one_change("DELETE", "All members", done):
        done.update(
            _delete_people(
                User.objects.filter(role=User.Role.MEMBER, date_joined__lt=before)
            )
        )
        _delete_unused(files)
    return done


def new_password() -> str:
    letters = "".join(secrets.choice(PASSWORD_LETTERS) for _ in range(8))
    return f"Gym-{letters[:4]}-{letters[4:]}"


def _people(count: int) -> list[tuple[str, str, str]]:
    """First name, last name and gender of so many people, no name twice."""
    people = []
    for number in range(count):
        gender = "FM"[number % 2]
        names, turn = FIRST_NAMES[gender], number // 2
        first = names[turn % len(names)]
        # The last names move on by seven, and by one more in every round.
        place = turn * 7 + number + turn // len(names)
        people.append((first, LAST_NAMES[place % len(LAST_NAMES)], gender))
    return people


def _new_member(branch, person, number: int, rng: Random):
    """An account that can sign in at once, and its password."""
    first, last, gender = person
    name, password = slugify(f"{first} {last}").replace("-", "."), new_password()
    if User.objects.filter(email=f"{name}{TEST_DOMAIN}").exists():
        name = f"{name}{number}"
    user = User.objects.create_user(
        f"{name}{TEST_DOMAIN}",
        password,
        first_name=first,
        last_name=last,
        gender=gender,
        role=User.Role.MEMBER,
        is_email_verified=True,
        home_branch=branch,
        date_of_birth=timezone.localdate() - timedelta(days=rng.randint(7000, 17000)),
    )
    member = user.member_profile
    tall = rng.randint(152, 170) if gender == "F" else rng.randint(165, 186)
    member.height_cm, member.weight_kg = tall, round((tall / 100) ** 2 * 24)
    member.goal, member.experience_level = rng.choice(GOALS), rng.choice(LEVELS)
    member.save()
    return member, password


def _sales_of(plan: str, state: str, turn: int) -> list[int]:
    """Days ago on which this member paid, the oldest first."""
    today = timezone.localdate()
    if state in ("joined today", "has not paid yet"):
        return [0]
    if state == "renews every month":
        return monthly_until(today + timedelta(days=9 + 3 * turn), 4 + turn)
    if state == "ends this week":
        return monthly_until(today + timedelta(days=1 + turn), 2 + turn % 3)
    if state == "renewed once":
        return [120 + 4 * turn, 28 + 4 * turn]
    if state == "not renewed":
        return [98 + 9 * turn]
    if state == "cancelled":
        return [40 + turn]
    first, step = {
        STUDENT: (35, 24),
        ANNUAL: (70, 37),
        COUPLE: (50, 37),
        ELITE: (20, 37),
    }[plan]
    return [first + step * turn + (6 if state == "frozen" else 0)]


def _after_sale(subscription, state: str) -> None:
    today = timezone.localdate()
    if state == "frozen":
        subscription.freeze(today - timedelta(days=3), 14)
    elif state == "cancelled":
        subscription.status = subscription.Status.CANCELLED
        subscription.cancel_reason = "Moved to another city"
        subscription.save()


def add_test_members(per_branch: int = 10) -> list[dict]:
    """Members with different memberships in every branch, for a look at the panel.

    Returns name, email, password, branch and membership of each. The passwords are
    stored nowhere else. Payments carry the gateway Payment.TEST_MEMBER: the panel
    counts them, and every invoice says that no money was taken.
    """
    if User.objects.filter(email__iendswith=TEST_DOMAIN).exists():
        raise ValueError("There are test members already. Remove them first.")
    plans = {plan.slug: plan for plan in MembershipPlan.objects.filter(is_active=True)}
    missing = {row[0] for row in (*PATTERN, *LAST_OF_BRANCH) if row[0]} - set(plans)
    if missing:
        raise ValueError(f"These plans are missing: {', '.join(sorted(missing))}")

    rng, branches = Random(11), list(Branch.objects.order_by("pk"))
    people = iter(_people(per_branch * len(branches)))
    made, details = [], {}
    with _one_change("CREATE", "Test members", details):
        for turn, branch in enumerate(branches):
            for place in range(per_branch):
                plan, state = PATTERN[place % len(PATTERN)]
                if plan is None:
                    plan, state = LAST_OF_BRANCH[turn % len(LAST_OF_BRANCH)]
                if state == "pays for two" and place + 1 == per_branch:
                    state = "running"  # No place left for the partner.
                member, password = _new_member(branch, next(people), len(made), rng)
                made.append(
                    {
                        "member": member,
                        "password": password,
                        "plan": plans[plan],
                        "state": state,
                        "turn": turn,
                    }
                )
        _sell(made)
        _visit(made, branches, rng)
        details.update(members=len(made), branches=len(branches))
    return [_login_row(row) for row in made]


def _sell(made: list[dict]) -> None:
    """The oldest sale first, so that the invoice numbers follow the dates."""
    methods = ("UPI", "CARD", "CASH", "UPI", "NET_BANKING")
    sales = []
    for number, row in enumerate(made):
        if row["state"] == "partner":
            continue
        days = _sales_of(row["plan"].slug, row["state"], row["turn"])
        joined = timezone.localdate() - timedelta(days=days[0])
        both = [row] + ([made[number + 1]] if row["state"] == "pays for two" else [])
        for one in both:
            _joined(one["member"], joined)
        method = "EMI" if row["plan"].slug == ELITE else methods[number % 5]
        sales += [(back, number, method) for back in days]
    for back, number, method in sorted(sales, key=lambda sale: (-sale[0], sale[1])):
        row = made[number]
        if row["state"] == "has not paid yet":
            _start_checkout(row, method)
            continue
        subscription = sell_plan(
            row["member"], row["plan"], back, method, gateway=Payment.TEST_MEMBER
        )
        if row["state"] == "pays for two":
            _share_with(made[number + 1]["member"], subscription)
        _after_sale(subscription, row["state"])
    pack = ClassPack.objects.filter(is_active=True).order_by("price").first()
    for row in made:
        # Classic has no classes; every second one buys them as a pack.
        if pack and row["state"] == "renews every month" and row["turn"] % 2 == 0:
            _sell_pack(row["member"], pack, 5 + row["turn"])


def _joined(member, day) -> None:
    moment = timezone.make_aware(datetime.combine(day, time(10)))
    moment = min(moment, timezone.now())
    type(member).objects.filter(pk=member.pk).update(joined_on=day, created_at=moment)
    User.objects.filter(pk=member.user_id).update(date_joined=moment)


def _start_checkout(row: dict, method: str) -> None:
    from apps.billing.services import quote_plan

    quote = quote_plan(row["plan"], row["member"])
    start = timezone.localdate()
    payment = Payment.objects.create(
        member=row["member"],
        branch=row["member"].branch,
        purpose=Payment.Purpose.MEMBERSHIP,
        amount=quote.total,
        gst_amount=quote.gst,
        method=method,
        gateway=Payment.TEST_MEMBER,
    )
    Subscription.objects.create(
        member=row["member"],
        plan=row["plan"],
        branch=row["member"].branch,
        payer=row["member"].user,
        payment=payment,
        start_date=start,
        end_date=add_months(start, row["plan"].duration_months) - timedelta(days=1),
    )


def _share_with(partner, shared) -> None:
    Subscription.objects.create(
        member=partner,
        plan=shared.plan,
        branch=partner.branch,
        payer=shared.payer,
        payment=shared.payment,
        start_date=shared.start_date,
        end_date=shared.end_date,
        status=shared.status,
    )


def _sell_pack(member, pack, days_ago: int) -> None:
    quote = quote_pack(pack)
    record_sale(
        member,
        Payment.Purpose.CLASS_PACK,
        quote.total,
        quote.gst,
        days_ago,
        class_pack=pack,
        gateway=Payment.TEST_MEMBER,
    )
    CreditWallet.objects.create(
        member=member,
        balance=pack.credits,
        expires_on=timezone.localdate() + timedelta(days=pack.validity_days - days_ago),
    )


def _visit(made: list[dict], branches: list, rng: Random) -> None:
    """Eight weeks of visits, only on days that a membership covers."""
    for row in made:
        add_visits(row["member"], rng, rng.uniform(0.15, 0.55), 0)
    for branch in branches:
        add_snapshots(branch)


def _login_row(row: dict) -> dict:
    member = row["member"]
    subscription = member.subscriptions.order_by("-end_date", "-pk").first()
    return {
        "name": member.user.get_full_name(),
        "email": member.user.email,
        "password": row["password"],
        "branch": member.branch.name,
        "city": member.branch.city,
        "membership": row["plan"].name,
        "status": subscription.get_status_display(),
        "start": subscription.start_date,
        "end": subscription.end_date,
        "note": row["state"],
    }
