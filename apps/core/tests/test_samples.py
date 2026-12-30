import csv
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.db.models import F
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.administration.models import (
    AuditLog,
    EquipmentAsset,
    MaintenanceTicket,
    StaffShift,
)
from apps.administration.services import TEST_DOMAIN, without_samples
from apps.attendance.models import CheckIn
from apps.billing.models import Coupon, Invoice, MembershipPlan, Payment, Subscription
from apps.blog.models import Article
from apps.classes.models import ClassSession
from apps.core.models import Branch
from apps.custom_admin.services import sample_sales
from apps.enquiries.models import Enquiry
from apps.store.models import Order, Product
from apps.trainers.models import TrainerProfile

PASSWORD = "Strong#Pass123"  # noqa: S105


def run(*args, **options) -> str:
    output = StringIO()
    call_command(*args, stdout=output, **options)
    return output.getvalue()


@override_settings(DEBUG=True)
class ClearDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            run("seed_demo", password=PASSWORD)

    def own_member(self):
        """The owner's account, with a membership and a test payment of its own."""
        user = User.objects.create_user("own@gym.in", PASSWORD, role="MEMBER")
        payment = Payment.objects.create(
            member=user.member_profile, purpose="MEMBERSHIP", amount=1180, status="PAID"
        )
        Payment.objects.filter(pk=payment.pk).update(paid_at=F("created_at"))
        payment.refresh_from_db()
        Invoice.objects.create(payment=payment, taxable_amount=1000, gst_amount=180)
        return user, payment

    def test_people_and_sales_go_and_the_gym_stays(self):
        User.objects.create_superuser("boss@gym.in", PASSWORD)
        user, payment = self.own_member()
        kept = (Branch, MembershipPlan, TrainerProfile, ClassSession, Article, Product)
        before = [model.objects.count() for model in kept]

        self.assertIn("The sample data is gone.", run("clear_demo"))

        self.assertEqual([model.objects.count() for model in kept], before)
        gone = (Subscription, Order, Enquiry, CheckIn, StaffShift, MaintenanceTicket)
        for model in gone:
            self.assertFalse(model.objects.exists(), model.__name__)
        self.assertFalse(EquipmentAsset.objects.exclude(status="WORKING").exists())
        samples = User.objects.filter(email__endswith="@example.com")
        self.assertEqual(set(samples.values_list("role", flat=True)), {"TRAINER"})
        self.assertEqual(list(Payment.objects.all()), [payment])
        self.assertEqual(Invoice.objects.get().payment, payment)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(Coupon.objects.exclude(used_count=0).exists())
        entry = AuditLog.objects.first()
        self.assertEqual((entry.action, entry.model_name), ("DELETE", "Sample data"))

    def test_clear_members_counts_first_and_then_deletes_only_old_ones(self):
        moment = timezone.now()
        team = User.objects.exclude(role="MEMBER").count()
        members = User.objects.filter(role="MEMBER")
        count, sessions = members.count(), ClassSession.objects.count()

        seen = run("clear_members", before=moment.isoformat())
        self.assertIn(f"members to delete: {count}", seen)
        self.assertNotIn("Deleted", seen)
        self.assertEqual(members.count(), count)

        newer, payment = self.own_member()
        with self.captureOnCommitCallbacks(execute=True):
            seen = run("clear_members", before=moment.isoformat(), yes=True)
        self.assertIn("members to delete: 0", seen)
        self.assertEqual(list(members), [newer])
        self.assertEqual(User.objects.exclude(role="MEMBER").count(), team)
        self.assertEqual(ClassSession.objects.count(), sessions)
        self.assertFalse(Subscription.objects.exists() or CheckIn.objects.exists())
        others = Payment.objects.filter(member__isnull=False).exclude(pk=payment.pk)
        self.assertFalse(others.exists())
        entry = AuditLog.objects.first()
        self.assertEqual((entry.action, entry.model_name), ("DELETE", "All members"))

    def test_clear_members_needs_a_clear_past_moment(self):
        for wrong in ("soon", "2026-13-45T10:00", "2026-01-01T10:00", "2999-01-01T10:00Z"):
            with self.assertRaisesMessage(CommandError, "past moment"):
                run("clear_members", before=wrong, yes=True)

    def test_the_last_admin_is_not_deleted(self):
        with self.assertRaisesMessage(CommandError, "createsuperuser"):
            run("clear_demo")
        self.assertTrue(User.objects.filter(email="admin@example.com").exists())


@override_settings(DEBUG=True)
class TestMembersTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            run("seed_demo", password=PASSWORD)
            cls.boss = User.objects.create_superuser("boss@gym.in", PASSWORD)
            run("clear_demo")
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "logins.csv"
                run("test_members", "add", logins=path)
                with path.open(encoding="utf-8") as file:
                    cls.rows = list(csv.DictReader(file))

    def test_ten_members_in_every_branch_with_different_memberships(self):
        for branch in Branch.objects.all():
            members = branch.members.filter(user__email__endswith=TEST_DOMAIN)
            self.assertEqual(members.count(), 10, branch)
            plans = members.values_list("subscriptions__plan", flat=True)
            self.assertEqual(len(set(plans)), MembershipPlan.objects.count(), branch)
        self.assertEqual(
            set(Subscription.objects.values_list("status", flat=True)),
            {"ACTIVE", "EXPIRED", "FROZEN", "CANCELLED", "PENDING"},
        )
        self.assertEqual(len({row["email"] for row in self.rows}), 60)
        self.assertEqual(len({row["password"] for row in self.rows}), 60)

    def test_the_listed_password_signs_in(self):
        for row in self.rows[::9]:
            self.client.logout()
            self.client.post(
                reverse("accounts:login"),
                {"username": row["email"], "password": row["password"]},
            )
            user = User.objects.get(email=row["email"])
            self.assertEqual(self.client.session.get("_auth_user_id"), str(user.pk))
            self.assertEqual(user.get_full_name(), row["name"])

    def test_the_panel_counts_them_and_calls_the_sales_tests(self):
        self.assertEqual(sample_sales(), 0)
        paid = Payment.objects.filter(paid_at__isnull=False)
        self.assertEqual(paid.count(), Invoice.objects.count())
        self.assertTrue(all(payment.is_test for payment in paid))
        self.client.force_login(self.boss)
        with without_samples():
            page = self.client.get(reverse("admin:sales"))
        self.assertContains(page, "test payment")
        self.assertContains(page, "60 <strong>test members</strong>")
        self.assertNotContains(page, "Only real data is counted")

    def test_invoice_numbers_follow_the_dates(self):
        days = Invoice.objects.order_by("pk").values_list("payment__paid_at", flat=True)
        days = [moment.date() for moment in days if moment]
        # The class packs are sold last.
        packs = Payment.objects.filter(purpose="CLASS_PACK").count()
        self.assertEqual(days[:-packs], sorted(days[:-packs]))

    def test_they_can_be_removed_again(self):
        self.assertIn("60 test members removed", run("test_members", "remove"))
        for model in (Payment, Invoice, Subscription, CheckIn):
            self.assertFalse(model.objects.exists(), model.__name__)
        self.assertFalse(User.objects.filter(email__endswith=TEST_DOMAIN).exists())
        self.assertTrue(User.objects.filter(pk=self.boss.pk).exists())

    def test_a_second_run_and_a_file_in_the_project_are_refused(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            self.assertRaisesMessage(CommandError, "already"),
        ):
            run("test_members", "add", logins=Path(folder) / "logins.csv")
        with self.assertRaisesMessage(CommandError, "outside the project"):
            run("test_members", "add", logins=Path("logins.csv"))


class LiveSiteTests(TestCase):
    @override_settings(DEBUG=False)
    def test_nothing_happens_on_a_live_site(self):
        for command in (["clear_demo"], ["test_members", "remove"]):
            with self.assertRaises(CommandError):
                run(*command)
