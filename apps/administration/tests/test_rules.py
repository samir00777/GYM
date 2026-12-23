"""Staff office rules for unusual moments."""

from datetime import timedelta

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.administration.forms import (
    AnnouncementForm,
    ReportFilterForm,
    StaffShiftForm,
)
from apps.administration.middleware import current_actor
from apps.administration.models import AuditLog, MaintenanceTicket, ReportExport
from apps.administration.services import log_action, retention_by_month
from apps.administration.signals import log_save
from apps.core.models import Branch
from apps.core.testing import (
    form_error,
    give_membership,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)

from .test_models import make_asset

LONG_AGO = "0001-01-01"


class AdministrationRuleTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.admin = make_user("ADMIN")
        self.manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.client.force_login(self.admin)

    def url(self, name, *args):
        return reverse(f"administration:{name}", args=args)

    def test_announcements(self):
        past = timezone.localtime() - timedelta(days=2)
        when = {"ends_at": past.strftime("%Y-%m-%dT%H:%M")}
        form = AnnouncementForm(when, user=self.admin)
        self.assertIn("in the future", form_error(form, "ends_at"))
        lost = make_user("BRANCH_MANAGER")
        self.assertIn("no branch yet", form_error(AnnouncementForm({}, user=lost)))
        form = AnnouncementForm({"starts_at": f"{LONG_AGO}T00:00"}, user=self.admin)
        self.assertIn("between 1900 and 2100", form_error(form, "starts_at"))
        start = timezone.localtime() + timedelta(days=1)
        data = {
            "title": "Holiday",
            "body": "We close at noon.",
            "audience": "ALL",
            "starts_at": start.strftime("%Y-%m-%dT%H:%M"),
            "ends_at": (start + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
        }
        answer = self.client.post(self.url("announcement_create"), data, follow=True)
        self.assertContains(answer, "The announcement goes out on")

    def test_report_years(self):
        data = {"date_from": LONG_AGO, "date_to": LONG_AGO}
        self.assertFalse(ReportFilterForm(data, user=self.admin).is_valid())
        for name in ("revenue", "attendance"):
            self.assertEqual(self.client.get(self.url(name), data).status_code, 200)
            answer = self.client.get(self.url("export", name), data)
            self.assertEqual(answer.status_code, 302, name)
        answer = self.client.get(self.url("roster"), {"week": LONG_AGO})
        self.assertEqual(answer.status_code, 200)

    def test_shift_form_needs_a_branch(self):
        form = StaffShiftForm({}, user=make_user("BRANCH_MANAGER"))
        self.assertTrue(form.errors)

    def test_audit_log_of_a_visitor_and_of_loaded_data(self):
        for user, name in ((AnonymousUser(), None), (self.admin, self.admin)):
            token = current_actor.set((user, None))
            self.assertEqual(log_action("DELETE", "Coupon", 5).actor, name)
            current_actor.reset(token)
        before = AuditLog.objects.count()
        self.assertIn(
            "revenue", str(ReportExport.objects.create(report_type="revenue"))
        )
        log_save(Branch, self.branch, created=True, raw=True)
        self.assertEqual(AuditLog.objects.count(), before)
        page = self.client.get(self.url("audit_log"), {"action": "DELETE"})
        self.assertEqual(
            {row.action for row in page.context["object_list"]}, {"DELETE"}
        )

    def test_retention_counts_a_cancelled_member_as_gone(self):
        month = timezone.localdate().replace(day=1)
        give_membership(
            make_member(self.branch),
            start_date=month - timedelta(days=60),
            status="CANCELLED",
        )
        last, current = retention_by_month(1)
        self.assertEqual((last["at_start"], last["is_current"]), (1, False))
        self.assertEqual(current["kept"], 0)

    def test_equipment(self):
        today = timezone.localdate()
        make_asset(self.branch, "Old bike", next_service_due=today)
        make_asset(self.branch, "New bike", next_service_due=today + timedelta(days=9))
        page = self.client.get(self.url("equipment"), {"status": "SERVICE_DUE"})
        self.assertContains(page, "Old bike")
        self.assertNotContains(page, "New bike")

    def test_tickets(self):
        asset = make_asset(self.branch, "Rower", status="OUT_OF_ORDER")
        first, second = (
            MaintenanceTicket.objects.create(
                asset=asset, description=text, reported_by=self.admin
            )
            for text in ("Loose belt", "Broken screen")
        )
        url = self.url("ticket_resolve", first.pk)
        answer = self.client.post(url, follow=True)
        self.assertContains(answer, "still has other open tickets")
        answer = self.client.post(url, follow=True)
        self.assertContains(answer, "This ticket was already closed.")
        asset.status = "RETIRED"
        asset.save()
        url = self.url("ticket_resolve", second.pk)
        self.assertContains(self.client.post(url, follow=True), "Rower stays retired.")
        asset.status = "WORKING"
        asset.save()
        data = {"asset": asset.pk, "description": "The seat does not move."}
        answer = self.client.post(self.url("ticket_create"), data)
        self.assertRedirects(answer, self.url("equipment"))
        trainer = make_trainer(self.branch)
        self.client.force_login(trainer.user)
        url = self.url("ticket_create")
        self.assertRedirects(self.client.post(url, data), url)

    def test_report_form_order(self):
        today = timezone.localdate()
        data = {"date_from": today, "date_to": today - timedelta(days=1)}
        form = ReportFilterForm(data, user=self.manager)
        self.assertIn("before the start", form_error(form, "date_to"))
        with self.assertRaises(ValidationError):
            form.fields["date_from"].clean(LONG_AGO)
