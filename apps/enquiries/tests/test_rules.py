"""Lead rules: who sees what, limits, and a lost lead that comes back."""

from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.forms import form_stamp
from apps.core.testing import make_branch, make_user
from apps.enquiries import services
from apps.enquiries.models import Enquiry


class EnquiryRuleTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.visit = {
            "name": "Asha",
            "phone": "9876543210",
            "email": "asha@example.com",
            "branch": self.branch,
            "valid_on": timezone.localdate(),
        }

    def test_helpers(self):
        self.assertFalse(services.is_rate_limited(None))
        self.assertEqual(services.branch_from_param(str(self.branch.pk)), self.branch)
        self.assertEqual(services.branch_from_param(self.branch.slug), self.branch)
        self.assertIsNone(services.branch_from_param("9" * 40))

    def test_leads_by_role(self):
        lead = Enquiry.objects.create(name="A", phone="9000000001", branch=self.branch)
        self.assertIn(lead, services.visible_leads(make_user("ADMIN")))
        self.assertFalse(services.visible_leads(make_user("BRANCH_MANAGER")).exists())

    def test_lost_lead_that_asks_for_a_new_day_is_open_again(self):
        trial = services.request_trial_pass(**self.visit)
        Enquiry.objects.filter(pk=trial.enquiry_id).update(status="LOST")
        trial.valid_on -= timedelta(days=3)
        trial.save()
        again = services.request_trial_pass(**self.visit)
        again.enquiry.refresh_from_db()
        self.assertEqual((again.pk, again.enquiry.status), (trial.pk, "TRIAL"))

    def test_pass_made_at_the_desk_counts_as_a_walk_in(self):
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(desk)
        url = reverse("enquiries:trial")
        data = {
            **self.visit,
            "branch": self.branch.pk,
            "opened": form_stamp(10),
        }
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(Enquiry.objects.get().source, "WALK_IN")

    def test_too_many_requests_from_one_address(self):
        with mock.patch("apps.enquiries.services.is_rate_limited", return_value=True):
            for name in ("trial", "create"):
                url = reverse(f"enquiries:{name}")
                data = {
                    **self.visit,
                    "branch": self.branch.pk,
                    "interest": "MEMBERSHIP",
                    "preferred_time": "ANY",
                    "source": "WEBSITE",
                    "opened": form_stamp(10),
                }
                answer = self.client.post(url, data)
                self.assertContains(answer, "talk to us directly", status_code=429)
        self.assertEqual(Enquiry.objects.count(), 0)

    def test_form_that_comes_back_too_fast_or_without_a_stamp(self):
        url = reverse("enquiries:trial")
        data = {**self.visit, "branch": self.branch.pk}
        for stamp in ("", "made up", form_stamp(1), form_stamp(25 * 3600)):
            answer = self.client.post(url, {**data, "opened": stamp})
            self.assertContains(answer, "press the button once more")
        # The answer holds a new stamp: a moment later the same details are accepted.
        fresh = answer.context["form"]["opened"].value()
        later = timezone.now() + timedelta(seconds=5)
        with mock.patch("django.utils.timezone.now", return_value=later):
            answer = self.client.post(url, {**data, "opened": fresh})
        self.assertEqual(answer.status_code, 302)
