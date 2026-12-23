"""B7: health answers only with consent, parents of members under 18, "My data"."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.services import ASK_PASSWORD
from apps.administration.models import AuditLog
from apps.attendance.services import check_in_member
from apps.billing.models import Payment
from apps.billing.services import start_membership
from apps.core import legal
from apps.core.legal import Purpose
from apps.core.models import ConsentRecord
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_user,
)
from apps.members import services
from apps.members.forms import SCREENING_QUESTIONS
from apps.members.models import GuardianConsent

PARENT = {
    "name": "Meera Das",
    "relation": "PARENT",
    "phone": "98765 43210",
    "agree": "on",
    "signed_name": "meera  das",
}


def url(name, *args):
    return reverse(f"members:{name}", args=args)


def birthday(years, days=0):
    """The birthday of somebody who turned this old some days ago."""
    today = timezone.localdate()
    try:
        born = today.replace(year=today.year - years)
    except ValueError:  # 29 February
        born = today.replace(year=today.year - years, day=28)
    return born - timedelta(days=days)


class PrivacyTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.user = self.member.user
        self.client.force_login(self.user)

    def sign(self):
        answers = dict.fromkeys(SCREENING_QUESTIONS, "no")
        data = {**answers, "waiver_accepted": "on", "consent": "on"}
        self.user.first_name, self.user.last_name = "Asha", "Rao"
        self.user.save()
        return self.client.post(url("health"), {**data, "signed_name": "Asha Rao"})

    def test_b7_health_answers_are_stored_with_a_consent(self):
        self.assertEqual(self.sign().status_code, 302)
        record = ConsentRecord.objects.get(purpose=Purpose.HEALTH)
        self.assertEqual(
            (record.user, record.source), (self.user, "health declaration")
        )
        self.sign()
        self.assertEqual(ConsentRecord.objects.filter(purpose="HEALTH").count(), 1)

    def test_b7_taking_the_consent_back_deletes_the_answers(self):
        self.sign()
        self.member.medical_notes = "Asthma"
        self.member.save()
        self.assertContains(self.client.get(url("privacy")), "Given on")
        data = {"purpose": "HEALTH", "action": "withdraw"}
        self.assertRedirects(self.client.post(url("privacy"), data), url("privacy"))
        self.member.refresh_from_db()
        self.assertEqual(self.member.medical_notes, "")
        self.assertFalse(self.member.health_declarations.exists())
        self.assertFalse(legal.has_consent(self.user, Purpose.HEALTH))

    def test_b7_medical_notes_need_the_same_consent(self):
        data = {
            "goal": "GET_FIT",
            "experience_level": "BEGINNER",
            "medical_notes": "Asthma",
        }
        answer = self.client.post(url("profile_edit"), data)
        self.assertContains(answer, "only when you agree")
        self.client.post(url("profile_edit"), {**data, "health_consent": "on"})
        self.member.refresh_from_db()
        self.assertEqual(self.member.medical_notes, "Asthma")
        self.assertTrue(legal.has_consent(self.user, Purpose.HEALTH))
        self.assertNotContains(self.client.get(url("profile_edit")), "health_consent")

    def test_b7_saving_the_profile_without_the_box_gives_no_consent(self):
        data = {"goal": "GET_FIT", "experience_level": "BEGINNER"}
        self.assertRedirects(
            self.client.post(url("profile_edit"), data), url("profile")
        )
        self.assertFalse(legal.has_consent(self.user, Purpose.HEALTH))

    def test_b7_a_member_can_join_and_sign_on_paper_instead(self):
        start_membership(
            self.member, make_plan(), self.member.branch, timezone.localdate()
        )
        self.client.force_login(make_user("FRONT_DESK", home_branch=self.member.branch))
        page = url("staff_detail", self.member.pk)
        self.assertContains(self.client.get(page), "Not signed")
        self.client.post(url("papers", self.member.pk), {"action": "paper"})
        self.assertContains(self.client.get(page), "Signed on paper")
        self.member.refresh_from_db()
        steps = services.build_dashboard(self.member)["steps"]
        self.assertTrue(next(s for s in steps if s["url"] == "members:health")["done"])
        self.member.paper_declaration_on -= timedelta(days=400)
        self.assertFalse(services.has_paper_declaration(self.member))

    def test_b7_offers_can_be_switched_on_and_off(self):
        for action, expected in (("give", True), ("give", True), ("withdraw", False)):
            data = {"purpose": "OFFERS_WHATSAPP", "action": action}
            self.client.post(url("privacy"), data)
            self.assertIs(
                legal.has_consent(self.user, Purpose.OFFERS_WHATSAPP), expected
            )
        self.assertEqual(ConsentRecord.objects.count(), 1)
        give = {"purpose": "HEALTH", "action": "give"}
        self.assertRedirects(self.client.post(url("privacy"), give), url("health"))
        self.client.post(url("privacy"), {"purpose": "TERMS", "action": "withdraw"})
        self.assertFalse(ConsentRecord.objects.filter(purpose="TERMS").exists())

    def test_b7_managers_type_the_password_and_each_look_is_noted(self):
        self.member.health_declarations.create(
            signed_name="A", answers={"heart": "yes", "details": "Old heart surgery"}
        )
        manager = make_user("BRANCH_MANAGER", home_branch=self.member.branch)
        self.client.force_login(manager)
        page = url("staff_detail", self.member.pk)
        self.assertContains(self.client.get(page), "Old heart surgery")
        looks = AuditLog.objects.filter(action="VIEW", object_id=self.member.pk)
        self.assertEqual(looks.get().actor, manager)
        session = self.client.session
        session[ASK_PASSWORD] = True
        session.save()
        hidden = self.client.get(page)
        self.assertNotContains(hidden, "Old heart surgery")
        self.assertContains(hidden, "Type your password")
        self.assertEqual(looks.count(), 1)

    def test_b7_export_has_the_consents_and_deletion_removes_them(self):
        legal.record_consent(Purpose.OFFERS_EMAIL, source="my data", user=self.user)
        legal.record_consent(Purpose.PRIVACY, source="tour", email=self.user.email)
        data = services.export_member_data(self.member)
        self.assertEqual(data["consent_records"][0]["source"], "my data")
        self.assertFalse({"login_codes", "recovery_codes"} & set(data))
        services.anonymise_member(self.member)
        self.assertFalse(ConsentRecord.objects.exists())


class UnderEighteenTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.member = make_member(self.branch)
        self.user = self.member.user
        self.user.date_of_birth = birthday(15)
        self.user.save()
        self.client.force_login(self.user)
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)

    def papers(self, **data):
        self.client.force_login(self.desk)
        answer = self.client.post(url("papers", self.member.pk), data)
        self.client.force_login(self.user)
        return answer

    def test_b7_the_eighteenth_birthday_counts(self):
        for born, minor in ((birthday(18), False), (birthday(18, -1), True)):
            self.user.date_of_birth = born
            self.assertIs(self.user.is_minor(), minor, born)
        self.user.date_of_birth = None
        self.assertFalse(self.user.is_minor())

    def test_b7_pages_wait_for_the_parent(self):
        for page in (url("dashboard"), reverse("workouts:history")):
            self.assertRedirects(self.client.get(page), url("guardian"))
        answer = self.client.get(url("dashboard"), headers={"HX-Request": "true"})
        self.assertEqual(answer.headers["HX-Redirect"], url("guardian"))
        for page in ("privacy", "data_export", "delete_account"):
            self.assertEqual(self.client.get(url(page)).status_code, 200, page)

    def test_b7_the_parent_signs_and_the_front_desk_confirms(self):
        for change, message in (
            ({"agree": ""}, "This field is required"),
            ({"signed_name": "Somebody"}, "Sign with the name of the parent"),
            (
                {"name": self.user.get_full_name(), "signed_name": "x"},
                "This is your own name",
            ),
            ({"phone": "12"}, "phone"),
        ):
            answer = self.client.post(url("guardian"), {**PARENT, **change})
            self.assertContains(answer, message)
        self.assertFalse(GuardianConsent.objects.exists())
        self.assertRedirects(self.client.post(url("guardian"), PARENT), url("guardian"))
        self.assertContains(self.client.get(url("dashboard")), "Bring a parent")
        with self.assertRaisesMessage(ValidationError, "need a parent"):
            services.check_guardian(self.member)
        self.papers(action="confirm")
        guardian = GuardianConsent.objects.get()
        self.assertTrue(guardian.is_confirmed())
        self.assertEqual(guardian.confirmed_by, self.desk)
        services.check_guardian(type(self.member).objects.get(pk=self.member.pk))
        self.assertContains(self.client.get(url("guardian")), "Confirmed")

    def test_b7_no_money_and_no_door_before_that(self):
        with self.assertRaisesMessage(ValidationError, "need a parent"):
            start_membership(
                self.member, make_plan(), self.branch, timezone.localdate()
            )
        self.assertFalse(Payment.objects.exists())
        give_membership(self.member)
        with self.assertRaisesMessage(ValidationError, "need a parent"):
            check_in_member(self.member, self.branch, "QR")
        GuardianConsent.objects.create(
            member=self.member, name="Meera Das", confirmed_at=timezone.now()
        )
        member = type(self.member).objects.get(pk=self.member.pk)
        self.assertTrue(check_in_member(member, self.branch, "QR").pk)

    def test_b7_a_new_birthday_does_not_get_around_the_parent(self):
        GuardianConsent.objects.create(member=self.member, name="Meera Das")
        data = {"goal": "GET_FIT", "experience_level": "BEGINNER"}
        for born in ("1995-04-02", ""):
            answer = self.client.post(
                url("profile_edit"), {**data, "date_of_birth": born}
            )
            self.assertContains(answer, "The front desk corrects")
            account = {"name": "A B", "preferred_language": "en", "date_of_birth": born}
            answer = self.client.post(reverse("accounts:profile"), account)
            self.assertContains(answer, "The front desk corrects")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_minor())

    def test_b7_the_front_desk_corrects_a_birthday_or_refuses_a_form(self):
        GuardianConsent.objects.create(member=self.member, name="Meera Das")
        self.papers(action="refuse")
        self.assertFalse(GuardianConsent.objects.exists())
        for born in ("", "2026-02-31", "1890-01-01"):
            self.papers(action="birthday", date_of_birth=born)
            self.user.refresh_from_db()
            self.assertTrue(self.user.is_minor())
        self.papers(action="birthday", date_of_birth="1995-04-02")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_minor())
        self.assertEqual(self.client.get(url("dashboard")).status_code, 200)

    def test_b7_a_second_form_or_an_adult_changes_nothing(self):
        self.client.post(url("guardian"), PARENT)
        self.client.post(
            url("guardian"), {**PARENT, "name": "Other", "signed_name": "Other"}
        )
        self.assertEqual(GuardianConsent.objects.get().name, "Meera Das")
        self.papers(action="confirm")
        self.papers(action="confirm")
        self.assertEqual(GuardianConsent.objects.count(), 1)
        self.client.force_login(make_member().user)
        self.assertRedirects(self.client.get(url("guardian")), url("dashboard"))

    def test_b7_only_staff_of_the_branch_confirm(self):
        GuardianConsent.objects.create(member=self.member, name="Meera Das")
        papers = url("papers", self.member.pk)
        self.assertEqual(
            self.client.post(papers, {"action": "confirm"}).status_code, 403
        )
        self.client.force_login(make_user("FRONT_DESK", home_branch=make_branch()))
        self.assertEqual(
            self.client.post(papers, {"action": "confirm"}).status_code, 404
        )
        self.assertFalse(GuardianConsent.objects.get().is_confirmed())
