import json
from types import SimpleNamespace

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises.models import Exercise
from apps.exercises.services import load_library
from apps.programs import demo as programs_demo
from apps.programs.services import enroll_member
from apps.programs.tests.test_models import make_program
from apps.workouts import demo
from apps.workouts.models import SetLog, WorkoutSession

from .test_models import add_set, make_session

HTMX = {"HX-Request": "true"}


class WorkoutsViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        cls.member = make_member()
        cls.other = make_member()
        cls.bench = Exercise.objects.get(slug="barbell-bench-press")
        cls.squat = Exercise.objects.get(slug="back-squat")

    def setUp(self):
        self.client.force_login(self.member.user)

    def url(self, name, *args):
        return reverse(f"workouts:{name}", args=args)

    def set_data(self, **changes):
        return {
            "exercise": self.bench.pk,
            "set_type": "WORKING",
            "weight_kg": "60",
            "reps": "8",
            "rir": "2",
            **changes,
        }

    # Who gets in

    def test_pages_need_a_member(self):
        session = make_session(self.member, ended=False)
        pages = [
            self.url("history"),
            self.url("records"),
            self.url("logger", session.pk),
        ]
        actions = [
            self.url("start"),
            self.url("sync"),
            self.url("add_set", session.pk),
            self.url("finish", session.pk),
        ]
        for url in actions:
            self.assertEqual(self.client.get(url).status_code, 405)
        for user, check in (
            (None, lambda r, url: self.assertIn("/accounts/login/", r.url)),
            (
                make_user("FRONT_DESK"),
                lambda r, url: self.assertEqual(r.status_code, 403, url),
            ),
        ):
            self.client.logout()
            if user:
                self.client.force_login(user)
            for url in pages:
                check(self.client.get(url), url)
            for url in actions:
                check(self.client.post(url), url)

    def test_other_peoples_workouts_do_not_exist(self):
        session = make_session(self.other, ended=False)
        done = make_session(self.other)
        self.assertEqual(
            self.client.get(self.url("logger", session.pk)).status_code, 404
        )
        self.assertEqual(self.client.get(self.url("summary", done.pk)).status_code, 404)
        for name in ("add_set", "finish"):
            response = self.client.post(self.url(name, session.pk), self.set_data())
            self.assertEqual(response.status_code, 404)
        self.assertFalse(SetLog.objects.exists())

    # Starting

    def test_start_empty_and_for_one_exercise(self):
        response = self.client.post(self.url("start"), {"exercise": self.bench.pk})
        session = WorkoutSession.objects.get()
        self.assertRedirects(
            response, f"{self.url('logger', session.pk)}?exercise={self.bench.pk}"
        )
        response = self.client.post(self.url("start"), follow=True)
        self.assertContains(response, "already have a workout open")
        self.assertEqual(WorkoutSession.objects.count(), 1)

    def test_start_from_a_program_day(self):
        program = make_program()
        day = program.weeks.first().days.first()
        self.client.post(self.url("start"), {"program_day": day.pk})
        session = WorkoutSession.objects.get()
        self.assertEqual((session.program_day, session.title), (day, day.title))
        response = self.client.get(self.url("logger", session.pk))
        self.assertContains(response, "Today's plan", html=False)
        self.assertEqual(response.context["chosen"], str(self.squat.pk))
        session.delete()
        hidden = make_program(is_published=False).weeks.first().days.first()
        premium = make_program(is_premium=True).weeks.first().days.first()
        for day_id in (hidden.pk, 0, "x"):
            response = self.client.post(self.url("start"), {"program_day": day_id})
            self.assertEqual(response.status_code, 404)
        response = self.client.post(self.url("start"), {"program_day": premium.pk})
        self.assertRedirects(
            response, reverse("billing:plans"), fetch_redirect_response=False
        )
        self.assertFalse(WorkoutSession.objects.exists())

    # Logging

    def test_logger_shows_history_and_suggestion(self):
        add_set(make_session(self.member, days_ago=3), self.bench, 60, 8, rir=3)
        session = make_session(self.member, ended=False)
        response = self.client.get(self.url("logger", session.pk))
        self.assertContains(response, "No sets yet")
        past = response.context["logger_data"]["exercises"][self.bench.pk]
        self.assertEqual(past["suggestion"], "61.5")
        self.assertEqual(past["sets"], ["60 kg x 8, RIR 3"])
        self.assertContains(response, '<optgroup label="Chest">')

    def test_add_set_returns_the_row_and_flags_records(self):
        session = make_session(self.member, ended=False)
        url = self.url("add_set", session.pk)
        response = self.client.post(url, self.set_data(), headers=HTMX)
        self.assertContains(response, "60 kg \u00d7 8")
        self.assertContains(response, 'id="session-totals"')
        self.assertNotIn("HX-Trigger", response)
        response = self.client.post(url, self.set_data(weight_kg="70"), headers=HTMX)
        trigger = json.loads(response["HX-Trigger"])
        self.assertTrue(trigger["gainz:confetti"])
        self.assertIn("Barbell bench press", trigger["gainz:toast"])
        self.assertContains(response, "Record")
        self.assertRedirects(
            self.client.post(url, self.set_data()), self.url("logger", session.pk)
        )

    def test_add_set_refuses_bad_input(self):
        session = make_session(self.member, ended=False)
        url = self.url("add_set", session.pk)
        for changes in (
            {"reps": "0"},
            {"reps": ""},
            {"weight_kg": "-5"},
            {"weight_kg": "900"},
            {"rir": "15"},
            {"rir": "", "rpe": "11"},
            {"exercise": ""},
            {"set_type": "SUPER"},
        ):
            with self.subTest(changes=changes):
                response = self.client.post(url, self.set_data(**changes), headers=HTMX)
                self.assertEqual(response["HX-Retarget"], "#set-errors")
                self.assertContains(response, "<li>")
        self.assertFalse(session.sets.exists())
        response = self.client.post(url, self.set_data(reps="0"), follow=True)
        self.assertContains(response, "Reps: Ensure this value is greater than")

    def test_same_set_sent_twice_is_saved_once(self):
        session = make_session(self.member, ended=False)
        url = self.url("add_set", session.pk)
        data = self.set_data(client_id="abc-1")
        self.client.post(url, data, headers=HTMX)
        response = self.client.post(url, data, headers=HTMX)
        self.assertEqual(response["HX-Retarget"], "#set-list")
        self.assertEqual(session.sets.count(), 1)

    def test_changed_rest_time_is_remembered(self):
        session = make_session(self.member, ended=False)
        self.client.post(
            self.url("add_set", session.pk), self.set_data(rest_seconds="150")
        )
        self.assertEqual(self.member.rest_presets.get(exercise=self.bench).seconds, 150)
        response = self.client.get(self.url("logger", session.pk))
        rest = response.context["logger_data"]["exercises"][self.bench.pk]["rest"]
        self.assertEqual(rest, 150)

    def test_remove_set(self):
        session = make_session(self.member, ended=False)
        one = add_set(session, self.bench, 60, 5)
        foreign = add_set(make_session(self.other, ended=False), self.bench, 60, 5)
        url = self.url("add_set", session.pk)
        response = self.client.post(url, {"remove_set": foreign.pk}, headers=HTMX)
        self.assertEqual(response.status_code, 404)
        response = self.client.post(url, {"remove_set": one.pk}, headers=HTMX)
        self.assertContains(response, 'id="set-list"')
        self.assertFalse(session.sets.exists())

    # Finishing

    def test_finish(self):
        session = make_session(self.member, ended=False)
        url = self.url("finish", session.pk)
        response = self.client.post(url, follow=True)
        self.assertContains(response, "Log at least one set")
        add_set(session, self.bench, 60, 8, rir=1)
        response = self.client.post(
            url, {"title": " ", "mood": "GREAT", "notes": "Good one"}
        )
        self.assertRedirects(response, self.url("summary", session.pk))
        session.refresh_from_db()
        self.assertIsNotNone(session.ended_at)
        self.assertEqual(
            (session.title, session.mood, session.effort_points),
            ("Workout", "GREAT", 3),
        )
        self.assertRedirects(
            self.client.get(self.url("logger", session.pk)),
            self.url("summary", session.pk),
        )
        response = self.client.post(self.url("add_set", session.pk), self.set_data())
        self.assertEqual(response.status_code, 404)

    def test_finish_refuses_a_wrong_mood_and_discard_deletes(self):
        session = make_session(self.member, ended=False)
        add_set(session, self.bench, 60, 8)
        url = self.url("finish", session.pk)
        self.client.post(url, {"mood": "FURIOUS"})
        session.refresh_from_db()
        self.assertIsNone(session.ended_at)
        self.assertRedirects(
            self.client.post(url, {"discard": "1"}), self.url("history")
        )
        self.assertFalse(WorkoutSession.objects.exists())
        self.assertFalse(self.member.personal_records.exists())

    def test_summary(self):
        add_set(make_session(self.member, days_ago=4), self.bench, 60, 8)
        session = make_session(self.member)
        add_set(session, self.bench, 65, 8, rir=3)
        add_set(session, Exercise.objects.get(slug="plank"), 0, 3)
        response = self.client.get(self.url("summary", session.pk))
        self.assertContains(response, "Next time: 66.5 kg")
        self.assertContains(response, 'data-muscle="middle-chest" data-heat="4"')
        self.assertContains(response, "Record")
        empty = make_session(self.member)
        self.assertContains(
            self.client.get(self.url("summary", empty.pk)), "No sets were logged"
        )
        still_open = make_session(self.member, ended=False)
        self.assertRedirects(
            self.client.get(self.url("summary", still_open.pk)),
            self.url("logger", still_open.pk),
        )

    def test_summary_opens_for_the_assigned_trainer_only(self):
        session = make_session(self.member)
        trainer = make_trainer()
        self.client.force_login(trainer.user)
        url = self.url("summary", session.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
        assignment = trainer.client_assignments.create(member=self.member)
        response = self.client.get(url)
        self.assertContains(response, str(self.member.user))
        self.assertNotContains(response, "Share in the feed")
        assignment.is_active = False
        assignment.save()
        self.assertEqual(self.client.get(url).status_code, 404)

    # History and records

    def test_history(self):
        url = self.url("history")
        response = self.client.get(url)
        self.assertContains(response, "No workouts yet")
        self.assertContains(response, "Nothing logged in the last 7 days")
        session = make_session(self.member)
        add_set(session, self.bench, 60, 10)
        make_session(self.other)
        month = timezone.localdate(session.started_at)
        response = self.client.get(url, {"month": f"{month:%Y-%m}"})
        self.assertEqual(list(response.context["sessions"]), [session])
        self.assertContains(response, "600 kg")
        response = self.client.get(url, {"month": "2020-02"})
        self.assertContains(response, "No workouts in this month")
        self.assertContains(response, "?month=2020-01")
        for wrong in ("2999-01", "x", "0001-01"):
            self.assertEqual(self.client.get(url, {"month": wrong}).status_code, 200)
        make_session(self.member, ended=False)
        self.assertContains(self.client.get(url), "is still open")

    def test_history_shows_stalled_lifts(self):
        for days_ago in (30, 9, 3):
            add_set(make_session(self.member, days_ago=days_ago), self.bench, 80, 5)
        self.assertContains(self.client.get(self.url("history")), "Lifts that have")

    def test_records(self):
        url = self.url("records")
        self.assertContains(self.client.get(url), "No records yet")
        add_set(make_session(self.member, days_ago=4), self.bench, 60, 8)
        response = self.client.get(url, {"exercise": self.bench.slug})
        self.assertContains(response, "at least two workouts")
        add_set(make_session(self.member, days_ago=1), self.bench, 65, 8)
        response = self.client.get(url, {"exercise": self.bench.slug})
        self.assertContains(response, "65.0 kg")
        self.assertContains(response, "history-data")
        self.assertEqual(len(response.context["records"]), 2)
        self.assertEqual(self.client.get(url, {"exercise": "no"}).status_code, 404)

    # Offline sync

    def test_sync(self):
        session = make_session(self.member, ended=False)
        row = self.set_data(client_id="phone-1", session=session.pk)

        def post(body):
            return self.client.post(
                self.url("sync"), body, content_type="application/json"
            )

        for _ in range(2):
            response = post({"sets": [row]})
            self.assertEqual(response.json()["saved"], ["phone-1"])
        self.assertEqual(session.sets.count(), 1)
        for wrong in ("not json", "[]", '{"sets": 5}', "null"):
            self.assertEqual(post(wrong).status_code, 400)

    # Admin and demo

    def test_admin_lists_open(self):
        add_set(make_session(self.member), self.bench, 60, 8)
        self.member.rest_presets.create(seconds=60)
        self.client.force_login(make_user("ADMIN", is_staff=True, is_superuser=True))
        for model in ("workoutsession", "setlog", "personalrecord", "resttimerpreset"):
            url = reverse(f"admin:workouts_{model}_changelist")
            self.assertEqual(self.client.get(url, {"q": "a"}).status_code, 200)

    def test_demo_loads_twice(self):
        ctx = SimpleNamespace(
            trainers=[make_trainer()],
            members=[self.member, self.other, *(make_member() for _ in range(6))],
        )
        programs_demo.load(ctx)
        demo.load(ctx)
        count = SetLog.objects.count()
        demo.load(ctx)
        self.assertEqual(SetLog.objects.count(), count)
        self.assertTrue(self.member.personal_records.exists())
        response = self.client.get(self.url("history"))
        self.assertContains(response, "Overhead press")
        enrollment = enroll_member(
            self.member, self.member.enrollments.get().program, timezone.localdate()
        )
        self.client.post(
            self.url("start"), {"program_day": enrollment.today_workout().pk}
        )
        session = self.member.workout_sessions.get(ended_at__isnull=True)
        response = self.client.get(self.url("logger", session.pk))
        self.assertEqual(len(response.context["plan"]), 5)
