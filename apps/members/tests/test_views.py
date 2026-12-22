import json
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import (
    PASSWORD,
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_trainer,
    make_user,
)
from apps.members.models import HealthDeclaration, MemberNote

from .test_models import health_answers, make_goal

MEMBER_PAGES = [
    "dashboard",
    "profile",
    "profile_edit",
    "goal_create",
    "health",
    "delete_account",
]


class MembersViewTests(TestCase):
    def setUp(self):
        self.branch = make_branch(name="Indiranagar")
        self.member = make_member(self.branch)
        self.user = self.member.user
        self.client.force_login(self.user)

    def url(self, name, *args):
        return reverse(f"members:{name}", args=args)

    # Access

    def test_logged_out_visitors_go_to_login(self):
        self.client.logout()
        for name in [*MEMBER_PAGES, "qr", "data_export", "list"]:
            response = self.client.get(self.url(name))
            self.assertRedirects(
                response,
                f"{reverse('accounts:login')}?next={self.url(name)}",
                fetch_redirect_response=False,
            )

    def test_wrong_roles_get_403(self):
        self.assertEqual(self.client.get(self.url("list")).status_code, 403)
        for user in (make_trainer(self.branch).user, make_user("FRONT_DESK")):
            self.client.force_login(user)
            for name in [*MEMBER_PAGES, "qr", "data_export"]:
                self.assertEqual(self.client.get(self.url(name)).status_code, 403)

    # Dashboard

    def test_dashboard_leads_a_new_member_to_the_next_step(self):
        self.client.force_login(make_user())
        response = self.client.get(self.url("dashboard"))
        self.assertContains(response, "Choose your home branch")
        self.assertEqual(response.context["next_step"]["url"], "members:profile_edit")
        self.assertContains(response, "No plan yet")
        self.assertContains(response, "You have no membership yet")
        self.assertContains(response, "Set a goal")
        self.assertContains(response, "Nothing new")
        self.assertContains(response, "<h1>", count=1)

    def test_dashboard_with_data(self):
        from apps.administration.models import Announcement
        from apps.classes.models import ClassSession, ClassType, Studio
        from apps.community.models import Streak

        now = timezone.now()
        give_membership(self.member, make_plan(name="Pro Annual"))
        make_goal(self.member)
        HealthDeclaration.objects.create(
            member=self.member, waiver_accepted=True, signed_name="A", has_risk=True
        )
        Streak.objects.create(
            member=self.member, current=4, longest=9, last_active_date=now.date()
        )
        self.member.checkins.create(branch=self.branch, method="QR")
        self.member.workout_sessions.create(title="Push day")
        ends = {"ends_at": now + timedelta(days=3)}
        Announcement.objects.create(title="Pool closed", body="Repairs", **ends)
        Announcement.objects.create(
            title="Trainers only", body="x", audience="TRAINERS", **ends
        )
        Announcement.objects.create(
            title="Elsewhere", body="x", branch=make_branch(), **ends
        )
        session = ClassSession.objects.create(
            class_type=ClassType.objects.create(name="Spin class", slug="spin"),
            studio=Studio.objects.create(branch=self.branch, name="One", capacity=9),
            trainer=make_trainer(self.branch),
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=1),
            capacity=9,
        )
        session.bookings.create(member=self.member)

        response = self.client.get(self.url("dashboard"))
        for text in (
            "Pro Annual",
            "Spin class",
            "Pool closed",
            "Resume workout",
            "Longest so far: 9 days",
            "Doctor clearance needed",
            "1 of 10 people at Indiranagar",
        ):
            self.assertContains(response, text)
        for text in ("Trainers only", "Elsewhere", "Get started"):
            self.assertNotContains(response, text)

    # Profile and goals

    def test_profile_page_with_and_without_goals(self):
        self.assertContains(self.client.get(self.url("profile")), "No goals yet")
        make_goal(self.member, goal_type="LIFT", start_value=50, target_value=60)
        response = self.client.get(self.url("profile"))
        self.assertContains(response, self.member.member_code)
        self.assertContains(response, "Mark as reached")
        self.assertContains(response, "Value today")

    def test_profile_edit_saves_both_records(self):
        other = make_branch()
        response = self.client.post(
            self.url("profile_edit"),
            {
                "branch": other.pk,
                "goal": "LOSE_FAT",
                "experience_level": "BEGINNER",
                "height_cm": "172",
                "weight_kg": "70.5",
                "gender": "F",
                "date_of_birth": "1995-04-02",
                "emergency_phone": "+91 98765 43210",
            },
        )
        self.assertRedirects(response, self.url("profile"))
        self.member.refresh_from_db()
        self.assertEqual(self.member.branch, other)
        self.assertEqual(self.member.emergency_phone, "9876543210")
        self.assertEqual(self.member.user.gender, "F")
        self.assertEqual(self.member.measurements.count(), 1)

    def test_profile_edit_shows_errors(self):
        response = self.client.post(self.url("profile_edit"), {"height_cm": "9"})
        self.assertContains(response, "between 100 and 250")

    def test_goal_is_created_for_the_logged_in_member(self):
        day = timezone.localdate() + timedelta(days=40)
        data = {
            "goal_type": "VISITS",
            "start_value": 0,
            "target_value": 12,
            "target_date": day,
        }
        response = self.client.post(self.url("goal_create"), data)
        self.assertRedirects(response, self.url("dashboard"))
        self.assertEqual(self.member.goals.get().unit, "visits")
        data["target_date"] = "2020-01-01"
        response = self.client.post(self.url("goal_create"), data)
        self.assertContains(response, "Pick a date after today.")

    def test_goal_can_be_updated_reached_and_removed(self):
        goal = make_goal(
            self.member, goal_type="LIFT", start_value=50, target_value=100
        )
        url = self.url("profile")
        self.client.post(
            url, {"goal": goal.pk, "action": "update", "current_value": 75}
        )
        goal.refresh_from_db()
        self.assertEqual(goal.progress_percent(), 50)
        self.client.post(
            url, {"goal": goal.pk, "action": "update", "current_value": ""}
        )
        goal.refresh_from_db()
        self.assertEqual(goal.current_value, 75)
        response = self.client.post(
            url, {"goal": goal.pk, "action": "achieved"}, follow=True
        )
        self.assertContains(response, "data-celebrate")
        goal.refresh_from_db()
        self.assertTrue(goal.achieved)
        self.client.post(url, {"goal": goal.pk, "action": "remove"})
        self.assertFalse(self.member.goals.exists())

    def test_goal_of_another_member_is_404(self):
        goal = make_goal(make_member(self.branch))
        response = self.client.post(
            self.url("profile"), {"goal": goal.pk, "action": "remove"}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            self.client.post(self.url("profile"), {"goal": "x"}).status_code, 404
        )

    # Health declaration and QR code

    def test_health_declaration_stores_ip_and_warns(self):
        self.user.first_name, self.user.last_name = "Asha", "Rao"
        self.user.save()
        response = self.client.post(
            self.url("health"), health_answers(heart="yes"), follow=True
        )
        self.assertContains(response, "See a doctor before you train")
        declaration = self.member.health_declarations.get()
        self.assertEqual(declaration.ip_address, "127.0.0.1")
        self.assertTrue(declaration.has_risk)
        self.assertContains(self.client.get(self.url("health")), "You signed on")

    def test_health_declaration_without_consent_is_refused(self):
        response = self.client.post(self.url("health"), health_answers(consent=None))
        self.assertContains(response, "if you agree to store it")
        self.assertFalse(self.member.health_declarations.exists())

    def test_qr_code_is_a_private_svg(self):
        response = self.client.get(self.url("qr"))
        self.assertEqual(response["Content-Type"], "image/svg+xml")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertContains(response, "<svg")

    # Data rights

    def test_data_export_is_a_json_download(self):
        response = self.client.get(self.url("data_export"))
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(
            json.loads(response.content)["account"]["email"], self.user.email
        )

    def test_delete_account_needs_the_password(self):
        response = self.client.post(
            self.url("delete_account"), {"password": "wrong", "confirm": "on"}
        )
        self.assertContains(response, "That is not your password")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

        response = self.client.post(
            self.url("delete_account"), {"password": PASSWORD, "confirm": "on"}
        )
        self.assertRedirects(
            response, reverse("core:home"), fetch_redirect_response=False
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertNotIn("_auth_user_id", self.client.session)

    # Staff pages

    def test_staff_list_shows_only_the_own_branch(self):
        elsewhere = make_member()
        give_membership(self.member, make_plan(name="Pro Annual"))
        self.client.force_login(make_user("FRONT_DESK", home_branch=self.branch))
        response = self.client.get(self.url("list"))
        self.assertContains(response, "Pro Annual")
        self.assertNotContains(response, elsewhere.member_code)
        self.assertEqual(
            self.client.get(self.url("staff_detail", elsewhere.pk)).status_code, 404
        )
        self.client.force_login(make_user("ADMIN"))
        self.assertContains(self.client.get(self.url("list")), elsewhere.member_code)
        self.client.force_login(make_user("FRONT_DESK"))
        self.assertContains(self.client.get(self.url("list")), "No members match")

    def test_staff_list_search_and_filters(self):
        second = make_member(self.branch, goal="GAIN_STRENGTH")
        give_membership(self.member, end_date=timezone.localdate() + timedelta(days=5))
        HealthDeclaration.objects.create(
            member=second, signed_name="A", has_risk=True, waiver_accepted=True
        )
        self.client.force_login(make_user("BRANCH_MANAGER", home_branch=self.branch))
        for query, found in (
            ({"q": self.member.member_code}, [self.member]),
            ({"q": second.user.email}, [second]),
            ({"membership": "active"}, [self.member]),
            ({"membership": "ending"}, [self.member]),
            ({"membership": "none"}, [second]),
            ({"health": "clearance"}, [second]),
            ({"health": "missing"}, [self.member]),
            ({"goal": "GAIN_STRENGTH"}, [second]),
        ):
            response = self.client.get(
                self.url("list"), query, headers={"HX-Request": "true"}
            )
            self.assertTemplateNotUsed(response, "base.html")
            self.assertEqual(list(response.context["members"]), found, query)

    def test_staff_detail_and_notes(self):
        HealthDeclaration.objects.create(
            member=self.member,
            signed_name="A",
            has_risk=True,
            answers={"heart": "yes", "details": "Takes tablets"},
        )
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(desk)
        url = self.url("staff_detail", self.member.pk)
        response = self.client.get(url)
        self.assertContains(response, "Doctor clearance needed")
        self.assertNotContains(response, "Takes tablets")
        self.assertRedirects(self.client.post(url, {"note": "Prefers mornings"}), url)
        self.assertEqual(MemberNote.objects.get().author, desk)
        self.assertContains(self.client.get(url), "Prefers mornings")
        self.assertContains(self.client.post(url, {"note": " "}), "required")

        self.client.force_login(make_user("BRANCH_MANAGER", home_branch=self.branch))
        self.assertContains(self.client.get(url), "Takes tablets")
