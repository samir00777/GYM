import json
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.forms import form_stamp
from apps.core.models import ConsentRecord, SiteSetting
from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.enquiries.models import Enquiry, FollowUp, TrialPass


class EnquiriesViewTests(TestCase):
    def setUp(self):
        self.branch = make_branch(name="Powai")
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.data = {
            "name": "Asha",
            "phone": "98765 43210",
            "email": "asha@example.com",
            "branch": self.branch.pk,
            "interest": "MEMBERSHIP",
            "preferred_time": "MORNING",
            "source": "WEBSITE",
            "opened": form_stamp(10),
        }

    def url(self, name, *args):
        return reverse(f"enquiries:{name}", args=args)

    def lead(self, **fields):
        defaults = {
            "name": "Asha",
            "phone": "9876543210",
            "branch": self.branch,
            "assigned_to": self.desk,
        }
        return Enquiry.objects.create(**{**defaults, **fields})

    # Public forms

    def test_enquiry_form_fills_in_what_the_link_says(self):
        response = self.client.get(
            self.url("create"),
            {
                "branch": self.branch.slug,
                "source": "instagram",
                "interest": "CLASSES",
            },
        )
        self.assertEqual(
            response.context["form"].initial,
            {"branch": self.branch, "source": "INSTAGRAM", "interest": "CLASSES"},
        )
        self.assertContains(response, "<h1", count=1)

    def test_enquiry_is_saved_and_thanked(self):
        response = self.client.post(
            self.url("create") + "?utm_source=newsletter", self.data, follow=True
        )
        self.assertContains(response, "We got your enquiry")
        self.assertContains(response, "in the morning")
        lead = Enquiry.objects.get()
        self.assertEqual(
            (lead.phone, lead.utm_source, lead.ip_address, lead.assigned_to),
            ("9876543210", "newsletter", "127.0.0.1", self.desk),
        )

    def test_bad_enquiry_saves_nothing(self):
        for changes in ({"phone": "123"}, {"website": "x"}, {"branch": ""}):
            response = self.client.post(self.url("create"), {**self.data, **changes})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(Enquiry.objects.exists())

    def send(self, number=0, **headers):
        """One enquiry; another number is another phone."""
        data = {**self.data, "phone": f"98765{number:05d}"}
        return self.client.post(self.url("create"), data, **headers).status_code

    def test_fourth_enquiry_from_one_phone_shows_how_to_reach_us(self):
        SiteSetting.objects.update_or_create(
            pk=1, defaults={"phone": "080 4000 1234", "whatsapp": "918040001234"}
        )
        self.assertEqual([self.send() for _ in range(4)], [302, 302, 302, 429])
        self.assertEqual(self.send(number=1), 302)
        page = self.client.post(
            self.url("create"), {**self.data, "phone": "9876500000"}
        )
        self.assertContains(page, "080 4000 1234", status_code=429)
        self.assertContains(page, "wa.me/918040001234", status_code=429)
        with patch(
            "django.utils.timezone.now",
            return_value=timezone.now() + timedelta(hours=23),
        ):
            self.data["opened"] = form_stamp(10)
            self.assertEqual(self.send(), 429)
        with patch(
            "django.utils.timezone.now",
            return_value=timezone.now() + timedelta(hours=25),
        ):
            self.data["opened"] = form_stamp(10)
            self.assertEqual(self.send(), 302)

    def test_one_address_can_send_thirty_an_hour(self):
        answers = [self.send(number) for number in range(31)]
        self.assertEqual(answers, [302] * 30 + [429])

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_b1_visitors_behind_proxy_are_counted_separately(self):
        for number in range(40):
            address = (
                f"6.6.6.6, 203.0.113.{number}"  # visitors can write the first part
            )
            answer = self.send(number, headers={"X-Forwarded-For": address})
            self.assertEqual(answer, 302, number)
        self.assertEqual(Enquiry.objects.count(), 40)
        self.assertFalse(Enquiry.objects.filter(ip_address="6.6.6.6").exists())

    def test_thanks_page_without_an_enquiry(self):
        self.lead()
        response = self.client.get(self.url("thanks"))
        self.assertContains(response, "Talk to us")
        self.assertNotContains(response, "9876543210")

    def test_trial_pass_request(self):
        data = {**self.data, "valid_on": timezone.localdate()}
        self.assertContains(self.client.get(self.url("trial")), "Free trial pass")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url("trial"), data, follow=True)
        trial = TrialPass.objects.get()
        self.assertContains(response, trial.code)
        letters = [m for m in mail.outbox if m.to == ["asha@example.com"]]
        self.assertEqual(len(letters), 1)
        response = self.client.post(self.url("trial"), data)
        self.assertContains(response, "already has a trial pass")

    def test_b7_visitors_agree_to_the_notice_and_choose_offers(self):
        today = timezone.localdate()
        for name, changes, expected in (
            ("create", {}, ["PRIVACY"]),
            ("trial", {"valid_on": today, "offers": "on"}, ["OFFERS_EMAIL", "PRIVACY"]),
        ):
            page = self.client.get(self.url(name))
            self.assertContains(page, "/legal/privacy/")
            self.assertFalse(page.context["form"]["offers"].value())
            self.client.post(self.url(name), {**self.data, **changes})
            given = ConsentRecord.objects.filter(email="asha@example.com")
            purposes = given.order_by("purpose").values_list("purpose", flat=True)
            self.assertEqual(list(purposes), expected, name)
            given.delete()

    def test_b7_no_offers_without_an_email_and_no_consent_for_walk_ins(self):
        data = {**self.data, "email": "", "offers": "on"}
        self.assertContains(
            self.client.post(self.url("create"), data), "We need your email"
        )
        self.client.post(self.url("create"), {**data, "offers": ""})
        self.assertEqual(Enquiry.objects.count(), 1)
        self.client.force_login(self.desk)
        page = self.client.get(self.url("create"))
        self.assertNotIn("offers", page.context["form"].fields)
        self.client.post(self.url("create"), {**self.data, "phone": "9876500000"})
        self.assertEqual(Enquiry.objects.count(), 2)
        self.assertFalse(ConsentRecord.objects.exists())

    def test_trial_page_shows_no_details_of_an_older_enquiry(self):
        self.lead(name="Private Person", email="private@example.com")
        data = {**self.data, "name": "Ravi", "valid_on": timezone.localdate()}
        response = self.client.post(self.url("trial"), data, follow=True)
        self.assertContains(response, "Trial pass for Ravi")
        self.assertNotContains(response, "Private Person")
        self.assertNotContains(response, "private@example.com")

    def test_member_details_are_filled_in(self):
        member = make_member(self.branch)
        self.client.force_login(member.user)
        initial = self.client.get(self.url("trial")).context["form"].initial
        self.assertEqual(initial["email"], member.user.email)

    def test_trainers_cannot_send_the_forms(self):
        self.client.force_login(make_trainer(self.branch).user)
        for name in ("create", "trial"):
            self.assertEqual(self.client.get(self.url(name)).status_code, 403)

    def test_front_desk_adds_a_walk_in_without_the_rate_limit(self):
        self.client.force_login(self.desk)
        for _ in range(6):
            response = self.client.post(
                self.url("create"), {**self.data, "source": "WALK_IN"}
            )
            self.assertRedirects(response, self.url("pipeline"))
        self.assertEqual(
            Enquiry.objects.filter(
                source="WALK_IN", assigned_to=self.desk, ip_address=None
            ).count(),
            6,
        )

    # Access to the leads

    def test_lead_pages_are_for_staff(self):
        lead = self.lead()
        pages = [
            self.url("pipeline"),
            self.url("lead_detail", lead.pk),
            self.url("follow_up", lead.pk),
        ]
        for page in pages:
            self.assertRedirects(
                self.client.get(page),
                f"{reverse('accounts:login')}?next={page}",
                fetch_redirect_response=False,
            )
        for user in (make_member().user, make_trainer(self.branch).user):
            self.client.force_login(user)
            for page in pages:
                self.assertEqual(self.client.get(page).status_code, 403)

    def test_leads_of_others_are_404(self):
        self.client.force_login(self.desk)
        elsewhere = self.lead(branch=make_branch())
        colleague = self.lead(assigned_to=self.manager)
        for lead in (elsewhere, colleague):
            for name in ("lead_detail", "follow_up"):
                response = self.client.get(self.url(name, lead.pk))
                self.assertEqual(response.status_code, 404)
            response = self.client.post(self.url("status", lead.pk), {"status": "LOST"})
            self.assertEqual(response.status_code, 404)
        self.client.force_login(self.manager)
        response = self.client.get(self.url("lead_detail", colleague.pk))
        self.assertEqual(response.status_code, 200)

    # Board

    def test_board_without_leads(self):
        self.client.force_login(self.desk)
        self.assertContains(self.client.get(self.url("pipeline")), "No leads here")

    def test_board_shows_leads_by_step(self):
        lead = self.lead(status="CONTACTED")
        FollowUp.objects.create(
            enquiry=lead,
            notes="x",
            next_follow_up_at=timezone.now() - timedelta(hours=1),
        )
        self.lead(name="Hidden", branch=make_branch())
        self.client.force_login(self.manager)
        response = self.client.get(self.url("pipeline"))
        self.assertContains(response, "Call due")
        self.assertNotContains(response, "Hidden")
        self.assertContains(response, "<h1", count=1)
        totals = {c["status"]: c["total"] for c in response.context["columns"]}
        self.assertEqual((totals["CONTACTED"], totals["NEW"]), (1, 0))

    def test_status_filter_gives_pages(self):
        for _ in range(13):
            self.lead()
        self.client.force_login(self.desk)
        response = self.client.get(self.url("pipeline"), {"status": "NEW", "q": "ash"})
        self.assertEqual(len(response.context["leads"]), 12)
        response = self.client.get(self.url("pipeline"), {"status": "LOST"})
        self.assertContains(response, "No leads here")

    def test_moving_a_card(self):
        lead = self.lead()
        self.client.force_login(self.desk)
        url = self.url("status", lead.pk)
        response = self.client.post(
            url, {"status": "TRIAL"}, headers={"HX-Request": "true"}
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(
            json.loads(response["HX-Trigger"]), {"gainz:toast": "Asha moved to Trial."}
        )
        self.assertRedirects(
            self.client.post(url, {"status": "LOST"}),
            self.url("lead_detail", lead.pk),
        )
        self.assertEqual(self.client.post(url, {"status": "X"}).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)
        lead.refresh_from_db()
        self.assertEqual(lead.status, "LOST")

    # Lead page

    def test_follow_up_marks_the_lead_as_contacted(self):
        lead = self.lead()
        self.client.force_login(self.desk)
        page = self.url("lead_detail", lead.pk)
        self.assertContains(self.client.get(page), "Nobody has contacted")
        url = self.url("follow_up", lead.pk)
        self.assertContains(self.client.get(url), "Log a follow-up")
        response = self.client.post(url, {"channel": "CALL", "notes": ""})
        self.assertContains(response, "required")
        response = self.client.post(url, {"channel": "CALL", "notes": "Will visit"})
        self.assertRedirects(response, page)
        lead.refresh_from_db()
        self.assertEqual(lead.status, "CONTACTED")
        self.assertEqual(lead.follow_ups.get().staff, self.desk)
        self.assertContains(self.client.get(page), "Will visit")

    def test_only_managers_hand_a_lead_over(self):
        lead = self.lead()
        page = self.url("lead_detail", lead.pk)
        colleague = make_user("FRONT_DESK", home_branch=self.branch)
        outsider = make_user("FRONT_DESK", home_branch=make_branch())
        self.client.force_login(self.desk)
        response = self.client.post(page, {"assigned_to": colleague.pk})
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.manager)
        self.client.post(page, {"assigned_to": outsider.pk})
        lead.refresh_from_db()
        self.assertEqual(lead.assigned_to, self.desk)
        self.client.post(page, {"assigned_to": colleague.pk})
        lead.refresh_from_db()
        self.assertEqual(lead.assigned_to, colleague)
