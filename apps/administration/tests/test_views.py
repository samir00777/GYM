from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.administration.models import (
    Announcement,
    AuditLog,
    MaintenanceTicket,
    ReportExport,
    StaffShift,
)
from apps.attendance.models import CheckIn
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_trainer,
    make_user,
)

from .test_models import make_asset, pay

REPORTS = ("revenue", "attendance", "retention", "payroll")
STAFF_PAGES = ("dashboard", "equipment", "roster")
MANAGER_PAGES = (*REPORTS, "announcement_create", "audit_log")


def url(name, *args):
    return reverse(f"administration:{name}", args=args)


class AdministrationViewTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.branch = make_branch(name="Indiranagar")
        self.admin = make_user("ADMIN")
        self.manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.member = make_member(self.branch)
        patcher = patch(
            "apps.enquiries.services.conversion_rate", create=True, return_value=25
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def fill(self):
        """One of everything at this branch, and a payment at another one."""
        self.member.user.first_name = "Asha"
        self.member.user.phone = "9876543210"
        self.member.user.save()
        give_membership(
            self.member, start_date=self.today - timedelta(days=90), payer=None
        )
        CheckIn.objects.create(
            member=self.member,
            branch=self.branch,
            method="QR",
            checked_in_at=timezone.now() - timedelta(days=20),
        )
        pay(self.branch, 1180, gst_amount=180, member=self.member)
        self.other = make_branch(name="Powai")
        pay(self.other, 777)
        make_trainer(self.branch)
        asset = make_asset(self.branch, next_service_due=self.today)
        MaintenanceTicket.objects.create(asset=asset, description="Belt slips")
        StaffShift.objects.create(
            staff=self.desk,
            branch=self.branch,
            date=self.today,
            start_time="06:00",
            end_time="14:30",
        )
        Announcement.objects.create(
            title="Pool closed",
            body="Until Friday",
            branch=self.branch,
            ends_at=timezone.now() + timedelta(days=1),
        )

    def test_login_and_role_are_checked(self):
        for name in (*STAFF_PAGES, *MANAGER_PAGES, "ticket_create"):
            response = self.client.get(url(name))
            self.assertRedirects(
                response,
                f"{reverse('accounts:login')}?next={url(name)}",
                fetch_redirect_response=False,
            )
        for user, pages in (
            (self.member.user, (*STAFF_PAGES, *MANAGER_PAGES)),
            (make_trainer().user, (*STAFF_PAGES, *MANAGER_PAGES)),
            (self.desk, MANAGER_PAGES),
        ):
            self.client.force_login(user)
            for name in pages:
                self.assertEqual(self.client.get(url(name)).status_code, 403, name)
            for report in (*REPORTS, "at-risk"):
                response = self.client.get(url("export", report))
                self.assertEqual(response.status_code, 403, report)

    def test_every_page_without_data(self):
        nobody = make_user("BRANCH_MANAGER")
        for user in (self.admin, self.manager, nobody):
            self.client.force_login(user)
            for name in (*STAFF_PAGES, *MANAGER_PAGES, "ticket_create"):
                self.assertEqual(self.client.get(url(name)).status_code, 200, name)

    def test_every_page_with_data(self):
        self.fill()
        for user in (self.admin, self.manager):
            self.client.force_login(user)
            for name in (*STAFF_PAGES, *MANAGER_PAGES, "ticket_create"):
                self.assertEqual(self.client.get(url(name)).status_code, 200, name)

    def test_dashboard_hides_money_from_the_front_desk(self):
        self.fill()
        self.client.force_login(self.desk)
        response = self.client.get(url("dashboard"))
        self.assertContains(response, "Asha")
        self.assertContains(response, "https://wa.me/919876543210?text=Hi%20Asha")
        self.assertContains(response, "Last visit 20 days ago")
        self.assertNotContains(response, "Revenue")
        self.assertNotContains(response, "1,180")
        self.client.force_login(self.manager)
        response = self.client.get(url("dashboard"))
        self.assertContains(response, "₹1,180")
        self.assertNotContains(response, "777")

    def test_admin_can_choose_a_branch(self):
        self.fill()
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url("revenue")), "₹1,957")
        response = self.client.get(url("revenue"), {"branch": self.other.pk})
        self.assertContains(response, "₹777")
        self.assertNotContains(response, "₹1,180")
        response = self.client.get(url("dashboard"), {"branch": self.other.pk})
        self.assertNotContains(response, "₹1,180")

    def test_manager_cannot_reach_another_branch(self):
        self.fill()
        self.client.force_login(self.manager)
        for name in ("dashboard", "revenue"):
            response = self.client.get(url(name), {"branch": self.other.pk})
            self.assertContains(response, "₹1,180")
            self.assertNotContains(response, "777")

    def test_report_dates_are_checked(self):
        self.client.force_login(self.manager)
        for name in ("revenue", "attendance"):
            response = self.client.get(
                url(name), {"date_from": "2026-05-02", "date_to": "2026-05-01"}
            )
            self.assertContains(response, "must not be before the start")
            response = self.client.get(url(name), {"date_from": "2001-01-01"})
            self.assertContains(response, "two years or less")

    def test_exports_are_scoped_safe_and_logged(self):
        self.fill()
        self.member.user.first_name = "=HYPERLINK(1)"
        self.member.user.save()
        self.client.force_login(self.manager)
        for report in (*REPORTS, "at-risk"):
            response = self.client.get(url("export", report))
            self.assertEqual(response.status_code, 200, report)
            text = b"".join(response.streaming_content).decode()
            self.assertGreater(len(text.splitlines()), 1, report)
            self.assertNotIn("Powai", text)
            self.assertNotIn(",=HYPERLINK", text)
            entry = AuditLog.objects.filter(action="EXPORT").first()
            self.assertEqual(entry.actor, self.manager)
            self.assertEqual(entry.changes["report"], report)
        self.assertEqual(ReportExport.objects.count(), 5)
        self.assertEqual(self.client.get(url("export", "secrets")).status_code, 404)
        response = self.client.get(url("export", "revenue"), {"date_from": "soon"})
        self.assertRedirects(response, f"{url('revenue')}?date_from=soon")

    def test_manager_announces_to_the_own_branch_only(self):
        self.client.force_login(self.manager)
        now = timezone.localtime()
        data = {
            "title": "Pool closed",
            "body": "Until Friday",
            "audience": "MEMBERS",
            "branch": make_branch().pk,
            "starts_at": now.strftime("%Y-%m-%dT%H:%M"),
            "ends_at": (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
        }
        response = self.client.post(url("announcement_create"), data)
        self.assertContains(response, "The end must be after the start.")
        data["ends_at"] = (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(url("announcement_create"), data)
        self.assertRedirects(response, url("announcement_create"))
        announcement = Announcement.objects.get()
        self.assertEqual(announcement.branch, self.branch)
        self.client.post(url("announcement_create"), {"stop": announcement.pk})
        announcement.refresh_from_db()
        self.assertFalse(announcement.is_active)

    def test_manager_cannot_stop_another_branchs_announcement(self):
        announcement = Announcement.objects.create(
            title="Everyone", body="x", ends_at=timezone.now() + timedelta(days=1)
        )
        self.client.force_login(self.manager)
        response = self.client.post(
            url("announcement_create"), {"stop": announcement.pk}
        )
        self.assertEqual(response.status_code, 404)

    def test_member_reports_a_machine_at_the_own_branch(self):
        asset = make_asset(self.branch)
        foreign = make_asset(make_branch(), name="Rower")
        self.client.force_login(self.member.user)
        response = self.client.get(url("ticket_create"), {"asset": asset.pk})
        self.assertContains(response, "Treadmill 3")
        self.assertNotContains(response, "Rower")
        response = self.client.post(
            url("ticket_create"), {"asset": foreign.pk, "description": "Belt is torn"}
        )
        self.assertIn("asset", response.context["form"].errors)
        response = self.client.post(
            url("ticket_create"), {"asset": asset.pk, "description": "bad"}
        )
        self.assertContains(response, "Describe the problem")
        response = self.client.post(
            url("ticket_create"), {"asset": asset.pk, "description": "Belt is torn"}
        )
        self.assertRedirects(response, url("ticket_create"))
        asset.refresh_from_db()
        self.assertEqual(asset.status, "OUT_OF_ORDER")
        self.assertEqual(MaintenanceTicket.objects.get().reported_by, self.member.user)

    def test_staff_resolve_tickets_of_the_own_branch(self):
        ticket = MaintenanceTicket.objects.create(
            asset=make_asset(self.branch, status="OUT_OF_ORDER"), description="Belt"
        )
        foreign = MaintenanceTicket.objects.create(
            asset=make_asset(make_branch()), description="Seat"
        )
        self.client.force_login(self.member.user)
        response = self.client.post(url("ticket_resolve", ticket.pk))
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.desk)
        self.assertEqual(
            self.client.get(url("ticket_resolve", ticket.pk)).status_code, 405
        )
        self.assertEqual(
            self.client.post(url("ticket_resolve", foreign.pk)).status_code, 404
        )
        self.assertRedirects(
            self.client.post(url("ticket_resolve", ticket.pk)), url("equipment")
        )
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "RESOLVED")
        self.assertEqual(ticket.asset.status, "WORKING")

    def test_equipment_filters(self):
        make_asset(self.branch)
        make_asset(self.branch, name="Rower", status="OUT_OF_ORDER")
        make_asset(make_branch(), name="Foreign bike")
        self.client.force_login(self.desk)
        response = self.client.get(url("equipment"))
        self.assertNotContains(response, "Foreign bike")
        response = self.client.get(url("equipment"), {"status": "OUT_OF_ORDER"})
        self.assertNotContains(response, "Treadmill 3")
        response = self.client.get(url("equipment"), {"q": "nothing"})
        self.assertContains(response, "No machine matches")

    def test_roster_changes(self):
        data = {
            "staff": self.desk.pk,
            "date": self.today.isoformat(),
            "start_time": "06:00",
            "end_time": "14:00",
        }
        self.client.force_login(self.desk)
        self.assertEqual(self.client.post(url("roster"), data).status_code, 403)
        self.client.force_login(self.manager)
        self.client.post(url("roster"), data)
        shift = StaffShift.objects.get()
        self.assertEqual(shift.branch, self.branch)
        response = self.client.post(url("roster"), data)
        self.assertContains(response, "already works from 06:00 to 14:00")
        response = self.client.post(url("roster"), {**data, "end_time": "05:00"})
        self.assertContains(response, "The end must be after the start.")
        stranger = make_user("FRONT_DESK", home_branch=make_branch())
        response = self.client.post(url("roster"), {**data, "staff": stranger.pk})
        self.assertIn("staff", response.context["form"].errors)
        other = make_user("BRANCH_MANAGER", home_branch=make_branch())
        self.client.force_login(other)
        response = self.client.post(url("roster"), {"delete": shift.pk})
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.manager)
        self.client.post(url("roster"), {"delete": shift.pk})
        self.assertFalse(StaffShift.objects.exists())
        self.assertEqual(
            self.client.get(url("roster"), {"week": "rubbish"}).status_code, 200
        )

    def test_audit_log_filters_and_scope(self):
        self.client.force_login(self.manager)
        self.client.get(url("export", "revenue"))
        make_plan(name="Gold")
        response = self.client.get(url("audit_log"))
        self.assertEqual(
            {entry.actor for entry in response.context["entries"]}, {self.manager}
        )
        self.client.force_login(self.admin)
        response = self.client.get(url("audit_log"), {"model_name": "MembershipPlan"})
        self.assertContains(response, "name: Gold")
        self.assertNotContains(response, "report: revenue")
        response = self.client.get(url("audit_log"), {"q": self.manager.email})
        self.assertContains(response, "report: revenue")
