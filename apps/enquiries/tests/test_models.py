from datetime import timedelta

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.core.forms import form_stamp
from apps.core.testing import make_branch, make_member, make_user
from apps.enquiries import services
from apps.enquiries.forms import EnquiryForm, FollowUpForm, TrialPassForm
from apps.enquiries.models import Enquiry, FollowUp, TrialPass


class EnquiriesModelTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.branch = make_branch()

    def lead(self, **fields):
        defaults = {"name": "Asha", "phone": "9876543210", "branch": self.branch}
        return Enquiry.objects.create(**{**defaults, **fields})

    def trial(self, **fields):
        defaults = {
            "name": "Asha",
            "phone": "9876543210",
            "email": "asha@example.com",
            "branch": self.branch,
            "valid_on": self.today,
        }
        return services.request_trial_pass(**{**defaults, **fields})

    # Models

    def test_mark_contacted_never_moves_a_lead_back(self):
        lead = self.lead()
        lead.mark_contacted()
        self.assertEqual(lead.status, "CONTACTED")
        lead.status = "TRIAL"
        lead.mark_contacted()
        self.assertEqual(lead.status, "TRIAL")
        lead.convert()
        lead.refresh_from_db()
        self.assertEqual(lead.status, "CONVERTED")

    def test_age_in_hours(self):
        lead = self.lead()
        lead.created_at = timezone.now() - timedelta(hours=5, minutes=30)
        self.assertEqual(lead.age_hours(), 5)

    def test_trial_pass_works_once_on_its_day(self):
        trial = TrialPass.objects.create(
            enquiry=self.lead(), branch=self.branch, valid_on=self.today
        )
        copy = TrialPass.objects.get(pk=trial.pk)
        self.assertTrue(trial.redeem())
        self.assertFalse(copy.redeem())
        tomorrow = TrialPass.objects.create(
            enquiry=self.lead(),
            branch=self.branch,
            valid_on=self.today + timedelta(days=1),
        )
        self.assertFalse(tomorrow.redeem())

    # Assignment

    def test_leads_go_round_the_front_desk(self):
        first = make_user("FRONT_DESK", home_branch=self.branch)
        second = make_user("FRONT_DESK", home_branch=self.branch)
        make_user("FRONT_DESK", home_branch=self.branch, is_active=False)
        make_user("FRONT_DESK", home_branch=make_branch())
        people = [services.assign_round_robin(self.lead()) for _ in range(3)]
        self.assertEqual(people, [first, second, first])

    def test_manager_gets_the_lead_when_there_is_no_front_desk(self):
        self.assertIsNone(services.assign_round_robin(self.lead()))
        manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.assertEqual(services.assign_round_robin(self.lead()), manager)

    def test_new_enquiry_notifies_the_branch(self):
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        elsewhere = make_user("BRANCH_MANAGER", home_branch=make_branch())
        with self.captureOnCommitCallbacks(execute=True):
            services.register_enquiry(
                Enquiry(name="Asha", phone="9876543210", branch=self.branch)
            )
        self.assertEqual(desk.notifications.get().title, "New lead: Asha")
        self.assertEqual(manager.notifications.count(), 1)
        self.assertEqual(elsewhere.notifications.count(), 0)

    def test_walk_in_stays_with_the_person_who_wrote_it_down(self):
        make_user("FRONT_DESK", home_branch=self.branch)
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        lead = services.register_enquiry(
            Enquiry(name="Asha", phone="9876543210", branch=self.branch), by_user=desk
        )
        self.assertEqual(lead.assigned_to, desk)

    # Funnel

    def test_link_enquiry_reuses_the_open_lead(self):
        lead = self.lead(status="CONTACTED")
        person = {
            "name": "Asha",
            "phone": lead.phone,
            "email": "asha@example.com",
            "status": "TOUR_BOOKED",
        }
        self.assertEqual(services.link_enquiry(branch=self.branch, **person), lead)
        lead.refresh_from_db()
        self.assertEqual((lead.status, lead.email), ("TOUR_BOOKED", person["email"]))
        self.assertNotEqual(services.link_enquiry(branch=make_branch(), **person), lead)

    def test_link_enquiry_does_not_reopen_a_closed_lead(self):
        lead = self.lead(status="LOST")
        new = services.link_enquiry(
            name="Asha",
            phone=lead.phone,
            email="",
            branch=self.branch,
            status="TOUR_BOOKED",
        )
        self.assertNotEqual(new, lead)

    def test_joining_converts_the_lead(self):
        from apps.billing.services import convert_enquiries

        lead = self.lead(status="TRIAL")
        member = make_member(self.branch)
        member.user.phone = "+919876543210"
        convert_enquiries(member)
        lead.refresh_from_db()
        self.assertEqual(lead.status, "CONVERTED")

    def test_conversion_rate_and_steps(self):
        self.assertEqual(services.conversion_rate(self.today, self.today), 0)
        for status in ("NEW", "TRIAL", "TOUR_BOOKED", "CONVERTED"):
            self.lead(status=status)
        self.lead(branch=make_branch())
        self.assertEqual(
            services.conversion_rate(self.today, self.today, self.branch), 25
        )
        self.assertEqual(services.conversion_rate(self.today, self.today), 20)
        steps = services.funnel_steps(Enquiry.objects.filter(branch=self.branch))
        self.assertEqual([step["count"] for step in steps], [4, 1, 1, 1])
        self.assertEqual([step["percent"] for step in steps], [100, 25, 25, 25])

    def test_next_call_comes_from_the_newest_follow_up(self):
        lead = self.lead()
        soon = timezone.now() + timedelta(days=1)
        FollowUp.objects.create(enquiry=lead, notes="Call", next_follow_up_at=soon)
        leads = services.with_next_follow_up(Enquiry.objects.all())
        self.assertEqual(leads.get().next_call, soon)
        FollowUp.objects.create(enquiry=lead, notes="Not interested")
        self.assertIsNone(leads.get().next_call)

    # Trial passes

    def test_trial_sets_the_status_and_mails_the_code(self):
        with self.captureOnCommitCallbacks(execute=True):
            trial = self.trial(name="D'Arcy")
        mail.outbox[:] = [m for m in mail.outbox if m.to == ["asha@example.com"]]
        self.assertEqual(trial.enquiry.status, "TRIAL")
        self.assertEqual(mail.outbox[0].to, ["asha@example.com"])
        self.assertIn(trial.code, mail.outbox[0].body)
        self.assertIn("D'Arcy", mail.outbox[0].body)
        self.assertIn(trial.code, mail.outbox[0].alternatives[0][0])

    def test_one_trial_for_each_phone_or_email(self):
        self.trial()
        for changes in ({"phone": "9876500000"}, {"email": "other@example.com"}):
            with self.assertRaises(ValidationError):
                self.trial(**changes)
        self.assertEqual(TrialPass.objects.count(), 1)

    def test_missed_pass_gets_a_new_day_but_a_used_one_does_not(self):
        trial = self.trial()
        old = self.today - timedelta(days=3)
        TrialPass.objects.update(valid_on=old)
        self.assertEqual(self.trial(), trial)
        trial.refresh_from_db()
        self.assertEqual(trial.valid_on, self.today)
        TrialPass.objects.update(valid_on=old, used=True)
        with self.assertRaises(ValidationError):
            self.trial()

    # Forms

    def test_enquiry_form_cleans_the_phone_and_refuses_bots(self):
        data = {
            "name": "Asha",
            "phone": "+91 98765 43210",
            "branch": self.branch.pk,
            "interest": "MEMBERSHIP",
            "preferred_time": "ANY",
            "source": "WEBSITE",
            "opened": form_stamp(10),
        }
        form = EnquiryForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["phone"], "9876543210")
        for changes, field in (
            ({"phone": "12345"}, "phone"),
            ({"website": "http://spam.example"}, "__all__"),
            ({"message": "http://a http://b http://c"}, "message"),
            ({"source": "WALK_IN"}, "source"),
        ):
            self.assertIn(field, EnquiryForm({**data, **changes}).errors)
        walk_in = EnquiryForm({**data, "source": "WALK_IN"}, is_staff=True)
        self.assertTrue(walk_in.is_valid(), walk_in.errors)

    def test_trial_form_limits_the_day(self):
        data = {
            "name": "Asha",
            "phone": "9876543210",
            "email": "asha@example.com",
            "branch": self.branch.pk,
            "opened": form_stamp(10),
        }
        for offset, valid in ((-1, False), (0, True), (30, True), (31, False)):
            day = self.today + timedelta(days=offset)
            self.assertEqual(TrialPassForm({**data, "valid_on": day}).is_valid(), valid)

    def test_follow_up_date_must_be_ahead(self):
        data = {"channel": "CALL", "notes": "Spoke", "next_follow_up_at": ""}
        self.assertTrue(FollowUpForm(data).is_valid())
        data["next_follow_up_at"] = "2020-01-01T10:00"
        self.assertIn("next_follow_up_at", FollowUpForm(data).errors)
