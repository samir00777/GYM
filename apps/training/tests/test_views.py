from datetime import timedelta
from unittest import mock

from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import Payment
from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.nutrition.models import MealPlan
from apps.programs.models import Program
from apps.training import services
from apps.training.models import (
    ClientAssignment,
    CoachCheckIn,
    Message,
    PTPackage,
    PTPurchase,
)

from .test_models import at, buy, make_package, open_every_day, run_session


def make_program(**fields):
    defaults = {
        "title": "Strong start",
        "slug": "strong-start",
        "goal": "GET_FIT",
        "level": "BEGINNER",
        "days_per_week": 3,
        "duration_weeks": 4,
        "summary": "Three days a week.",
        "is_published": True,
    }
    return Program.objects.create(**{**defaults, **fields})


class TrainingViewTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.trainer = make_trainer(self.member.branch)
        open_every_day(self.trainer)
        self.client.force_login(self.member.user)

    def login(self, person):
        self.client.force_login(getattr(person, "user", person))

    def act(self, session, action, **data):
        return self.client.post(
            reverse("training:session_action", args=[session.pk]),
            {"action": action, **data},
        )

    # Access

    def test_pages_need_the_right_role(self):
        purchase = buy(self.member, self.trainer)
        session = run_session(purchase)
        desk = make_user("FRONT_DESK", home_branch=self.member.branch)
        pages = [
            (reverse("training:session_request", args=[purchase.pk]), self.trainer),
            (reverse("training:sessions"), desk),
            (reverse("training:session_note", args=[session.pk]), desk),
            (reverse("training:clients"), self.member),
            (reverse("training:client_detail", args=[self.member.pk]), self.member),
            (reverse("training:assign", args=[self.member.pk]), self.member),
            (reverse("training:inbox"), desk),
            (reverse("training:conversation", args=[self.trainer.user_id]), desk),
            (reverse("training:checkin"), self.trainer),
        ]
        for url, wrong in pages:
            with self.subTest(url=url):
                self.client.logout()
                self.assertRedirects(
                    self.client.get(url),
                    f"{reverse('accounts:login')}?next={url}",
                    fetch_redirect_response=False,
                )
                self.login(wrong)
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_objects_of_other_people_are_not_found(self):
        purchase = buy(self.member, self.trainer)
        session = run_session(purchase)
        session.complete()
        self.login(make_member(branch=self.member.branch))
        for name, pk in (
            ("session_request", purchase.pk),
            ("session_note", session.pk),
            ("conversation", self.trainer.user_id),
        ):
            url = reverse(f"training:{name}", args=[pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)
        self.assertEqual(self.act(session, "cancel").status_code, 404)
        self.login(make_trainer())
        for name in ("client_detail", "assign"):
            url = reverse(f"training:{name}", args=[self.member.pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)
        self.login(make_user("BRANCH_MANAGER", home_branch=make_branch()))
        url = reverse("training:client_detail", args=[self.member.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    # Packages

    def test_packages_page(self):
        url = reverse("training:packages")
        self.assertEqual(self.client.get(url).status_code, 200)
        make_package()
        make_package(title="Online five", mode="ONLINE", trainer=self.trainer)
        self.assertContains(self.client.get(url), "Buy this package", count=2)
        self.client.logout()
        response = self.client.get(url, {"mode": "ONLINE", "trainer": "nobody"})
        self.assertContains(response, "No packages match")
        response = self.client.get(url, {"trainer": self.trainer.slug})
        self.assertContains(response, "Log in to buy", count=2)
        self.login(make_user("FRONT_DESK", home_branch=self.member.branch))
        self.assertContains(self.client.get(url), "Sell this package")
        self.login(self.trainer)
        self.assertNotContains(self.client.get(url), "this package</button>")

    def test_buying_a_package(self):
        url = reverse("training:purchase", args=[make_package().pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), reverse("training:packages"))
        self.assertFalse(PTPurchase.objects.exists())
        response = self.client.post(url, {"trainer": self.trainer.pk})
        self.assertContains(response, "Test payment")
        payment = Payment.objects.get()
        self.client.post(
            reverse("billing:callback"), {"order_id": payment.gateway_order_id}
        )
        self.assertTrue(PTPurchase.objects.get().is_active())
        self.assertContains(
            self.client.get(reverse("training:sessions")), "Book a session"
        )

    def test_selling_at_the_desk(self):
        package = make_package(trainer=self.trainer)
        url = reverse("training:purchase", args=[package.pk])
        data = {"member": self.member.member_code, "method": "CASH"}
        self.login(make_user("FRONT_DESK", home_branch=make_branch()))
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.login(make_user("FRONT_DESK", home_branch=self.member.branch))
        response = self.client.post(url, data, follow=True)
        purchase = PTPurchase.objects.get()
        self.assertTrue(purchase.is_active())
        book = reverse("training:session_request", args=[purchase.pk])
        self.assertContains(response, book)
        self.assertContains(self.client.get(book), self.member.member_code)
        self.client.post(book, {"starts_at": f"{at(1, 9):%Y-%m-%dT%H:%M}"})
        self.assertEqual(purchase.sessions.count(), 1)

    # Sessions

    def test_requesting_a_session(self):
        purchase = buy(self.member, self.trainer)
        url = reverse("training:session_request", args=[purchase.pk])
        self.assertContains(self.client.get(url), "Request this time")
        for wrong in ("", "x", f"{at(1, 3):%Y-%m-%dT%H:%M}"):
            response = self.client.post(url, {"starts_at": wrong})
            self.assertTrue(response.context["form"].errors)
        self.client.post(url, {"starts_at": f"{at(1, 9):%Y-%m-%dT%H:%M}"})
        self.assertEqual(purchase.sessions.get().starts_at, at(1, 9))
        self.trainer.availability.all().delete()
        self.assertContains(self.client.get(url), "no open times")

    def test_session_list_and_actions(self):
        url = reverse("training:sessions")
        self.assertContains(self.client.get(url), "no personal training yet")
        purchase = buy(self.member, self.trainer)
        session = services.book_pt_session(purchase, at(1, 9))
        self.assertNotContains(self.client.get(url), "Confirm</button>")
        self.act(session, "confirm")
        session.refresh_from_db()
        self.assertEqual(session.status, "REQUESTED")
        self.login(self.trainer)
        self.assertContains(self.client.get(url), "Confirm</button>")
        self.act(session, "confirm")
        session.refresh_from_db()
        self.assertEqual(session.status, "CONFIRMED")
        self.act(session, "nonsense")
        self.act(session, "cancel")
        self.assertContains(self.client.get(f"{url}?when=past"), "Cancelled")
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_online_link_must_be_a_web_address(self):
        purchase = buy(self.member, self.trainer, make_package(mode="ONLINE"))
        session = services.book_pt_session(purchase, at(1, 9))
        self.login(self.trainer)
        for link in ("javascript:alert(1)", "https://meet.example.com/a"):
            self.act(session, "confirm", meeting_link=link)
        session.refresh_from_db()
        self.assertEqual(session.meeting_link, "https://meet.example.com/a")
        self.login(self.member)
        response = self.client.get(reverse("training:sessions"))
        self.assertContains(response, "https://meet.example.com/a")

    def test_notes_and_rating(self):
        session = run_session(buy(self.member, self.trainer))
        url = reverse("training:session_note", args=[session.pk])
        self.login(self.trainer)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertRedirects(self.act(session, "complete"), url)
        self.assertTrue(self.client.post(url, {}).context["form"].errors)
        self.client.post(url, {"summary": "Deadlift 60 kg", "next_focus": "Grip"})
        self.login(self.member)
        self.assertNotContains(self.client.get(url), 'name="summary"')
        self.client.post(url, {"member_rating": 5, "summary": "Changed"})
        session.refresh_from_db()
        self.assertEqual(session.note.member_rating, 5)
        self.assertEqual(session.note.summary, "Deadlift 60 kg")
        past = self.client.get(f"{reverse('training:sessions')}?when=past")
        self.assertContains(past, "Deadlift 60 kg")

    # Clients

    def test_client_pages(self):
        self.login(self.trainer)
        clients = reverse("training:clients")
        self.assertContains(self.client.get(clients), "No clients yet")
        buy(self.member, self.trainer)
        self.assertContains(self.client.get(clients), self.member.user.first_name)
        response = self.client.get(clients, {"q": self.member.member_code})
        self.assertContains(response, self.member.user.first_name)
        self.assertContains(self.client.get(clients, {"q": "zzz"}), "No client matches")
        detail = reverse("training:client_detail", args=[self.member.pk])
        self.assertContains(self.client.get(detail), "No finished workouts yet")
        self.member.workout_sessions.create(
            title="Leg day",
            started_at=at(-1, 9),
            ended_at=at(-1, 10),
        )
        self.member.measurements.create(date=timezone.localdate(), weight_kg=70)
        run_session(PTPurchase.objects.get())
        response = self.client.get(detail)
        self.assertContains(response, "Leg day")
        self.assertContains(response, "70")
        self.login(make_user("BRANCH_MANAGER", home_branch=self.member.branch))
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.client.post(detail).status_code, 403)

    def test_assigning_a_plan(self):
        buy(self.member, self.trainer)
        program = make_program()
        hidden = make_program(slug="draft", title="Draft", is_published=False)
        meals = MealPlan.objects.create(
            title="Veg week",
            slug="veg-week",
            diet_type="VEG",
            goal="BALANCED",
            calories=2000,
            is_published=True,
        )
        self.login(self.trainer)
        url = reverse("training:assign", args=[self.member.pk])
        self.assertNotContains(self.client.get(url), hidden.title)
        for data in ({}, {"program": hidden.pk}):
            self.assertTrue(self.client.post(url, data).context["form"].errors)
        for _ in range(2):
            self.client.post(url, {"program": program.pk, "meal_plan": meals.pk})
        current = ClientAssignment.objects.get(is_active=True)
        self.assertEqual((current.program, current.meal_plan), (program, meals))
        self.assertEqual(self.member.enrollments.get().program, program)
        self.login(self.member)
        response = self.client.get(reverse("training:sessions"))
        self.assertContains(response, "Veg week")

    # Messages

    def test_messages(self):
        inbox = reverse("training:inbox")
        self.assertContains(self.client.get(inbox), "once you train with one")
        buy(self.member, self.trainer)
        self.assertContains(self.client.get(inbox), "No messages yet")
        url = reverse("training:conversation", args=[self.trainer.user_id])
        self.assertContains(self.client.get(url), "Write the first one")
        self.assertTrue(self.client.post(url, {"text": " "}).context["form"].errors)
        self.client.post(url, {"text": "Can we <b>start</b> at nine?"})
        self.login(self.trainer)
        self.assertContains(self.client.get(inbox), "1 new")
        url = reverse("training:conversation", args=[self.member.user_id])
        self.assertContains(self.client.get(url), "&lt;b&gt;start&lt;/b&gt;")
        message = Message.objects.get()
        self.assertTrue(message.is_read)
        htmx = {"HX-Request": "true"}
        response = self.client.get(url, {"last": message.pk}, headers=htmx)
        self.assertEqual(response.status_code, 204)
        response = self.client.get(url, {"last": 0}, headers=htmx)
        self.assertTemplateUsed(response, "training/_messages.html")
        self.assertTemplateNotUsed(response, "base.html")

    def test_message_files(self):
        buy(self.member, self.trainer)
        url = reverse("training:conversation", args=[self.trainer.user_id])
        script = SimpleUploadedFile("plan.pdf", b"<script>alert(1)</script>")
        response = self.client.post(url, {"attachment": script})
        self.assertTrue(response.context["form"].errors)
        field = Message._meta.get_field("attachment")
        with mock.patch.object(field, "storage", InMemoryStorage()):
            good = SimpleUploadedFile("plan.pdf", b"%PDF-1.4 test")
            self.client.post(url, {"attachment": good})
            self.assertTrue(Message.objects.get().attachment.name.endswith(".pdf"))

    # Weekly check-in

    def test_weekly_checkin(self):
        url = reverse("training:checkin")
        self.assertContains(self.client.get(url), "you do not have one yet")
        data = {
            "trainer": self.trainer.pk,
            "weight_kg": "72.5",
            "energy": 4,
            "sleep_hours": "7.5",
            "adherence": 80,
            "notes": "Good week",
        }
        self.client.post(url, data)
        self.assertFalse(CoachCheckIn.objects.exists())
        buy(self.member, self.trainer)
        self.assertContains(self.client.get(url), "Send check-in")
        response = self.client.post(url, {**data, "weight_kg": 5, "adherence": 300})
        self.assertEqual(
            set(response.context["form"].errors), {"weight_kg", "adherence"}
        )
        self.client.post(url, data)
        self.assertTrue(self.client.post(url, data).context["form"].errors)
        checkin = CoachCheckIn.objects.get()
        self.assertEqual(checkin.week_start.weekday(), 0)
        self.assertContains(self.client.get(url), "The next one opens on Monday")

        self.login(self.trainer)
        self.assertContains(
            self.client.get(reverse("training:clients")), "needs a reply"
        )
        detail = reverse("training:client_detail", args=[self.member.pk])
        self.client.post(detail, {"checkin": checkin.pk, "trainer_reply": " "})
        self.client.post(detail, {"checkin": checkin.pk, "trainer_reply": "Well done"})
        self.assertEqual(self.client.post(detail, {"checkin": 0}).status_code, 404)
        self.login(self.member)
        self.assertContains(self.client.get(url), "Well done")

    def test_expired_package_cannot_be_booked(self):
        purchase = buy(self.member, self.trainer)
        PTPurchase.objects.update(expires_on=timezone.localdate() - timedelta(days=1))
        url = reverse("training:session_request", args=[purchase.pk])
        self.assertContains(self.client.get(url), "no sessions left to book")
        self.client.post(url, {"starts_at": f"{at(1, 9):%Y-%m-%dT%H:%M}"})
        self.assertFalse(purchase.sessions.exists())
        self.assertEqual(PTPackage.objects.count(), 1)
