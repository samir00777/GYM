from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from apps.administration import services
from apps.administration.middleware import current_actor
from apps.administration.models import (
    Announcement,
    AuditLog,
    CommissionRule,
    EquipmentAsset,
    MaintenanceTicket,
)
from apps.attendance.models import CheckIn
from apps.billing.models import Coupon, Payment
from apps.classes.models import ClassSession, ClassType, Studio
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_trainer,
    make_user,
)
from apps.notifications.models import Notification, Reminder
from apps.training.models import PTPackage, PTPurchase, PTSession


def at(day: date, hour=10):
    return timezone.make_aware(datetime.combine(day, time(hour)))


def pay(branch, amount, day=None, **fields):
    values = {"purpose": "STORE", "status": "PAID", "gst_amount": 0, **fields}
    return Payment.objects.create(
        branch=branch,
        amount=amount,
        paid_at=at(day or timezone.localdate(), 0),
        **values,
    )


def make_asset(branch, name="Treadmill 3", **fields):
    number = EquipmentAsset.objects.count() + 1
    return EquipmentAsset.objects.create(
        branch=branch, name=name, serial_no=f"SN-{number}", **fields
    )


class AdministrationModelTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.branch = make_branch()

    # Audit log

    def test_log_action_outside_a_request(self):
        entry = services.log_action("EXPORT", "Payment", 5, {"rows": 3})
        self.assertIsNone(entry.actor)
        self.assertEqual(entry.object_id, "5")
        self.assertEqual(str(entry), "Exported Payment 5")

    def test_log_action_names_the_actor(self):
        user = make_user("ADMIN")
        token = current_actor.set((user, "10.0.0.7"))
        self.addCleanup(current_actor.reset, token)
        entry = services.log_action("UPDATE", "Coupon", 1)
        self.assertEqual((entry.actor, entry.ip_address), (user, "10.0.0.7"))

    def test_signals_log_changed_fields_only(self):
        plan = make_plan(price=1000)
        AuditLog.objects.all().delete()
        plan.price = 1200
        plan.save()
        entry = AuditLog.objects.get()
        self.assertEqual(entry.changes, {"price": ["1000.00", "1200"]})
        plan.save()
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_user_log_holds_no_personal_data(self):
        user = make_user()
        self.assertFalse(AuditLog.objects.exists())
        user.set_password("Another#Pass123")
        user.phone = "9876543210"
        user.save()
        self.assertFalse(AuditLog.objects.exists())
        user.role = "FRONT_DESK"
        user.save()
        entry = AuditLog.objects.get()
        self.assertEqual(entry.changes, {"role": ["MEMBER", "FRONT_DESK"]})

    def test_update_fields_limits_what_is_logged(self):
        user = make_user()
        user.role = "ADMIN"
        user.first_name = "Asha"
        user.save(update_fields=["first_name"])
        self.assertFalse(AuditLog.objects.exists())

    def test_deletes_and_coupons_are_logged(self):
        coupon = Coupon.objects.create(
            code="NEW10",
            discount_type="PERCENT",
            value=10,
            valid_from=self.today,
            valid_to=self.today,
        )
        coupon.delete()
        actions = AuditLog.objects.order_by("pk").values_list("action", "model_name")
        self.assertEqual(list(actions), [("CREATE", "Coupon"), ("DELETE", "Coupon")])

    def test_person_who_deletes_their_own_account(self):
        member = make_member()
        give_membership(member)
        token = current_actor.set((member.user, None))
        self.addCleanup(current_actor.reset, token)
        member.user.delete()
        connection.check_constraints()
        entry = AuditLog.objects.get(action="DELETE", model_name="User")
        self.assertIsNone(entry.actor)

    # Announcements

    def announce(self, **fields):
        now = timezone.now()
        values = {
            "title": "Pool closed",
            "body": "Until Friday",
            "starts_at": now - timedelta(minutes=1),
            "ends_at": now + timedelta(days=2),
            **fields,
        }
        return Announcement.objects.create(**values)

    def test_announcement_reaches_its_audience_once(self):
        member = make_member(self.branch)
        make_member()
        make_trainer(self.branch)
        announcement = self.announce(branch=self.branch, audience="MEMBERS")
        self.assertTrue(announcement.is_live())
        reminder = Reminder.objects.get()
        self.assertEqual(reminder.user, member.user)
        reminder.send()
        announcement.title = "Pool closed again"
        announcement.save()
        self.assertEqual(Reminder.objects.count(), 1)
        self.assertEqual(Notification.objects.get().title, "Pool closed")

    def test_stopped_announcement_is_not_sent(self):
        make_member(self.branch)
        announcement = self.announce(starts_at=timezone.now() + timedelta(hours=5))
        self.assertFalse(announcement.is_live())
        self.assertEqual(Reminder.objects.count(), 1)
        announcement.is_active = False
        announcement.save()
        self.assertFalse(Reminder.objects.exists())
        self.announce().delete()
        self.assertFalse(Reminder.objects.exists())

    def test_live_announcement_is_sent_by_the_reminder_command(self):
        make_member(self.branch)
        self.announce()
        command = "apps.notifications.management.commands.send_due_reminders"
        with (
            patch(f"{command}.send_tour_reminders", __name__="t"),
            patch(f"{command}.send_session_reminders", __name__="s"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            call_command("send_due_reminders", stdout=StringIO())
        self.assertEqual(mail.outbox[0].subject, "Pool closed")

    # Equipment

    def test_report_takes_the_machine_out_of_use_until_every_ticket_is_closed(self):
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        make_user("FRONT_DESK", home_branch=make_branch())
        member = make_member(self.branch)
        asset = make_asset(self.branch)
        tickets = [
            services.report_equipment(
                MaintenanceTicket(asset=asset, description="Belt slips"), member.user
            )
            for _ in range(2)
        ]
        asset.refresh_from_db()
        self.assertEqual(asset.status, "OUT_OF_ORDER")
        self.assertEqual(
            set(Notification.objects.values_list("user", flat=True)), {desk.pk}
        )
        for ticket, status in zip(tickets, ("OUT_OF_ORDER", "WORKING"), strict=True):
            ticket.refresh_from_db()
            ticket.resolve()
            asset.refresh_from_db()
            self.assertEqual(asset.status, status)

    def test_service_due(self):
        self.assertTrue(make_asset(self.branch, next_service_due=self.today))
        late = make_asset(self.branch, next_service_due=self.today - timedelta(days=1))
        soon = make_asset(self.branch, next_service_due=self.today + timedelta(days=1))
        self.assertTrue(late.is_service_due())
        self.assertFalse(soon.is_service_due())
        self.assertFalse(make_asset(self.branch).is_service_due())

    # Figures

    def test_revenue_counts_paid_money_of_the_branch(self):
        pay(self.branch, 1180, gst_amount=180)
        pay(self.branch, 500, self.today - timedelta(days=1))
        pay(self.branch, 999, status="REFUNDED")
        pay(self.branch, 999, self.today - timedelta(days=40))
        pay(make_branch(), 700)
        start = self.today - timedelta(days=6)
        rows = services.revenue_by_period(start, self.today, [self.branch.pk])
        self.assertEqual(len(rows), 7)
        self.assertEqual([row["amount"] for row in rows[-2:]], [500, 1180])
        self.assertEqual(rows[-1]["gst"], 180)
        self.assertEqual(rows[0]["amount"], 0)
        everything = services.revenue_by_period(start, self.today)
        self.assertEqual(sum(row["amount"] for row in everything), 2380)

    def test_long_periods_are_grouped(self):
        pay(self.branch, 100)
        for days, period in ((100, "week"), (400, "month")):
            start = self.today - timedelta(days=days)
            self.assertEqual(services.pick_period(start, self.today), period)
            rows = services.revenue_by_period(start, self.today)
            self.assertEqual(rows[-1]["amount"], 100)
            self.assertEqual(sum(row["amount"] for row in rows), 100)

    def test_members_at_risk(self):
        def member(last_visit=None, **membership):
            person = make_member(self.branch)
            give_membership(person, **membership)
            if last_visit is not None:
                CheckIn.objects.create(
                    member=person,
                    branch=self.branch,
                    method="QR",
                    checked_in_at=timezone.now() - timedelta(days=last_visit),
                )
            return person

        old = self.today - timedelta(days=60)
        member(3, start_date=old)
        member()  # joined yesterday, has had no time to visit
        member(40, start_date=old, status="FROZEN")
        member(40, start_date=old, end_date=self.today - timedelta(days=1))
        absent = member(20, start_date=old)
        never = member(start_date=old)
        ending = member(1, start_date=old, end_date=self.today + timedelta(days=5))
        renewed = member(1, start_date=old, end_date=self.today + timedelta(days=5))
        give_membership(renewed, start_date=self.today + timedelta(days=6))
        found = services.churn_risk_members([self.branch.pk])
        self.assertEqual(set(found), {absent, never, ending})
        self.assertFalse(services.churn_risk_members([make_branch().pk]))
        reasons = {m.pk: services.risk_row(m)["reasons"] for m in found}
        self.assertEqual(reasons[absent.pk], ["Last visit 20 days ago"])
        self.assertEqual(reasons[never.pk], ["No visit yet"])
        self.assertEqual(reasons[ending.pk], ["Plan ends in 5 days"])

    def test_retention(self):
        first = self.today.replace(day=1)
        last_month = (first - timedelta(days=1)).replace(day=1)
        early = last_month - timedelta(days=5)
        stays = make_member(self.branch)
        give_membership(stays, start_date=early)
        leaves = make_member(self.branch)
        give_membership(
            leaves,
            start_date=early,
            end_date=last_month + timedelta(days=9),
            status="EXPIRED",
        )
        joins = make_member(self.branch)
        give_membership(joins, start_date=last_month + timedelta(days=3))
        unpaid = make_member(self.branch)
        give_membership(unpaid, start_date=early, status="PENDING")
        rows = services.retention_by_month(2, [self.branch.pk])
        row = next(row for row in rows if row["day"] == last_month)
        self.assertEqual(
            (row["at_start"], row["kept"], row["left"], row["joined"], row["percent"]),
            (2, 1, 1, 1, 50),
        )
        self.assertIsNone(services.retention_by_month(2, [])[0]["percent"])

    def test_kpis(self):
        member = make_member(self.branch)
        give_membership(member)
        CheckIn.objects.create(member=member, branch=self.branch, method="QR")
        pay(self.branch, 250)
        with patch(
            "apps.enquiries.services.conversion_rate", create=True, return_value=25
        ):
            kpis = services.kpi_summary([self.branch.pk])
            without = services.kpi_summary([self.branch.pk], with_money=False)
        self.assertEqual(kpis["active_members"], 1)
        self.assertEqual(kpis["checkins_today"], 1)
        self.assertEqual(kpis["revenue_today"], 250)
        self.assertEqual(kpis["conversion_rate"], 25)
        self.assertNotIn("revenue_today", without)

    # Payroll

    def test_commission(self):
        trainer = make_trainer(self.branch, hourly_rate=1000)
        member = make_member(self.branch)
        package = PTPackage.objects.create(title="12", sessions_count=12, price=12000)
        purchase = PTPurchase.objects.create(
            member=member, package=package, trainer=trainer
        )
        yesterday = self.today - timedelta(days=1)
        for status in ("COMPLETED", "COMPLETED", "CANCELLED"):
            PTSession.objects.create(
                purchase=purchase,
                trainer=trainer,
                member=member,
                starts_at=at(yesterday),
                ends_at=at(yesterday, 11),
                status=status,
            )
        studio = Studio.objects.create(branch=self.branch, name="A", capacity=10)
        kind = ClassType.objects.create(name="Yoga", slug="yoga", description="Yoga")
        for hour, cancelled in ((7, False), (9, True)):
            ClassSession.objects.create(
                class_type=kind,
                studio=studio,
                trainer=trainer,
                starts_at=at(yesterday, hour),
                ends_at=at(yesterday, hour) + timedelta(minutes=90),
                capacity=10,
                is_cancelled=cancelled,
            )
        period = (yesterday, self.today)
        self.assertEqual(services.calculate_commission(trainer, *period), 0)
        CommissionRule.objects.create(applies_to="PT", percent=50)
        self.assertEqual(services.calculate_commission(trainer, *period), 1000)
        own = CommissionRule.objects.create(
            trainer=trainer, applies_to="PT", percent=60
        )
        CommissionRule.objects.create(applies_to="CLASSES", percent=40)
        # 60% of 2 x 1000 plus 40% of 1.5 hours at 1000
        self.assertEqual(
            services.calculate_commission(trainer, *period), Decimal("1800.00")
        )
        self.assertIn("60", str(own))

    def test_csv_cells_cannot_run_as_formulas(self):
        for text in ("=1+1", "+91", "-2", "@SUM(A1)", " =1", "\t=1"):
            self.assertTrue(services.safe_cell(text).startswith("'"), text)
        self.assertEqual(services.safe_cell("Asha"), "Asha")
        self.assertEqual(services.safe_cell(Decimal("-5.00")), Decimal("-5.00"))
        response = services.export_queryset_csv(
            ["=cmd()"], [("Name", lambda row: row)], "x.csv"
        )
        self.assertIn("'=cmd()", b"".join(response.streaming_content).decode())
