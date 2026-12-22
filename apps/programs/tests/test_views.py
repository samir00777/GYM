from datetime import timedelta
from types import SimpleNamespace

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import (
    give_membership,
    make_member,
    make_trainer,
    make_user,
)
from apps.exercises.models import Exercise, MuscleGroup
from apps.exercises.services import load_library
from apps.programs import demo
from apps.programs.models import DailyWorkout, Program, ProgramExercise, WODScore
from apps.programs.services import enroll_member, generate_program

from .test_models import make_program


class ProgramsViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        cls.member = make_member()
        cls.trainer = make_trainer()
        cls.today = timezone.localdate()

    def login(self, person):
        self.client.force_login(person.user)

    def assert_login_needed(self, url):
        self.assertRedirects(
            self.client.get(url), f"{reverse('accounts:login')}?next={url}"
        )

    # Finder and program page

    def test_finder_filters(self):
        url = reverse("programs:list")
        self.assertContains(self.client.get(url), "No program matches")
        make_program(title="Short one", weeks=4, gender_focus="ALL")
        make_program(title="Long one", weeks=12, days=4, gender_focus="WOMEN")
        make_program(title="Hidden draft", is_published=False)

        def titles(**query):
            programs = self.client.get(url, query).context["programs"]
            return [program.title for program in programs]

        self.assertEqual(titles(), ["Long one", "Short one"])
        self.assertEqual(titles(duration="long"), ["Long one"])
        self.assertEqual(titles(days="3"), ["Short one"])
        self.assertEqual(titles(gender_focus="WOMEN"), ["Long one", "Short one"])
        self.assertEqual(titles(gender_focus="MEN"), ["Short one"])
        self.assertEqual(titles(goal="nonsense"), ["Long one", "Short one"])
        response = self.client.get(url, headers={"HX-Request": "true"})
        self.assertNotContains(response, "<html")

    def test_program_page_has_week_tabs_and_day_tables(self):
        program = make_program(self.trainer.user)
        response = self.client.get(program.get_absolute_url(), {"week": 2})
        self.assertContains(response, "Week 4")
        self.assertEqual(response.context["week"].week_number, 2)
        self.assertContains(response, "Session 3")
        self.assertContains(response, "Goblet squat")
        bare = Program.objects.create(
            title="Bare",
            slug="bare",
            goal="GET_FIT",
            level="BEGINNER",
            days_per_week=1,
            duration_weeks=1,
            is_published=True,
        )
        self.assertContains(
            self.client.get(bare.get_absolute_url()), "not been written"
        )

    def test_drafts_and_personal_programs_are_private(self):
        draft = make_program(self.trainer.user, is_published=False)
        personal = generate_program(
            self.member,
            goal="GET_FIT",
            days=2,
            equipment="HOME",
            level="BEGINNER",
            minutes=45,
        )
        self.login(make_member())
        for program in (draft, personal):
            for name in ("detail", "pdf", "enroll"):
                url = reverse(f"programs:{name}", args=[program.slug])
                self.assertEqual(self.client.get(url).status_code, 404)
        self.login(self.trainer)
        self.assertContains(self.client.get(draft.get_absolute_url()), "Edit program")
        self.login(self.member)
        self.assertEqual(self.client.get(personal.get_absolute_url()).status_code, 200)

    def test_premium_program_shows_week_one_only(self):
        program = make_program(is_premium=True)
        response = self.client.get(program.get_absolute_url(), {"week": 3})
        self.assertEqual(response.context["week"].week_number, 1)
        self.assertContains(response, "See membership plans")
        pdf = reverse("programs:pdf", args=[program.slug])
        self.assertRedirects(self.client.get(pdf), program.get_absolute_url())
        self.login(self.member)
        enroll = reverse("programs:enroll", args=[program.slug])
        response = self.client.post(enroll, {"start_date": self.today})
        self.assertRedirects(
            response, reverse("billing:plans"), fetch_redirect_response=False
        )
        self.assertFalse(self.member.enrollments.exists())
        give_membership(self.member)
        self.client.post(enroll, {"start_date": self.today})
        self.assertTrue(self.member.enrollments.exists())

    def test_injured_member_sees_swaps(self):
        program = make_program()
        self.member.injuries.create(
            muscle_group=MuscleGroup.objects.get(slug="quads"), pain_level=6
        )
        self.assertNotContains(
            self.client.get(program.get_absolute_url()), "because of your injury"
        )
        self.login(self.member)
        response = self.client.get(program.get_absolute_url())
        self.assertContains(response, "Instead of Back squat, because of your injury")
        line = response.context["days"][0]["lines"][0]
        self.assertNotIn(line["exercise"].primary_muscle.slug, ("quads", "glutes"))

    def test_pdf_download(self):
        program = make_program()
        response = self.client.get(reverse("programs:pdf", args=[program.slug]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn(f"{program.slug}.pdf", response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF"))

    # Enrolment and today's workout

    def test_enroll(self):
        program = make_program()
        url = reverse("programs:enroll", args=[program.slug])
        self.assert_login_needed(url)
        self.login(self.trainer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.login(self.member)
        self.assertContains(self.client.get(url), "4 weeks, 3 training days a week")
        past = {"start_date": self.today - timedelta(days=1)}
        response = self.client.post(url, past)
        self.assertContains(response, "Choose today or a later date")
        response = self.client.post(url, {"start_date": self.today})
        self.assertRedirects(response, reverse("programs:my_program"))
        self.assertContains(self.client.get(url), "resets it to week 1")
        other = make_program(title="Another")
        response = self.client.get(reverse("programs:enroll", args=[other.slug]))
        self.assertContains(response, f"replaces your current program, {program}")

    def test_my_program_states(self):
        url = reverse("programs:my_program")
        self.assert_login_needed(url)
        self.login(self.member)
        self.assertContains(self.client.get(url), "not on a program yet")
        program = make_program()
        enrollment = enroll_member(self.member, program, self.today)
        response = self.client.get(url)
        self.assertContains(response, "Today: Session 1")
        self.assertContains(response, "Start this workout")
        self.assertEqual(sum(bool(day["day"]) for day in response.context["week"]), 3)
        for days_ago, text in (
            (1, "Rest day"),
            (-3, "Starts "),
            (40, "Finished. Pick your next program"),
        ):
            enrollment.start_date = self.today - timedelta(days=days_ago)
            enrollment.save()
            self.assertContains(self.client.get(url), text)

    def test_my_program_knows_open_and_done_workouts(self):
        program = make_program()
        enroll_member(self.member, program, self.today)
        day = program.weeks.first().days.first()
        session = self.member.workout_sessions.create(program_day=day)
        self.login(self.member)
        url = reverse("programs:my_program")
        self.assertContains(self.client.get(url), "Continue your workout")
        session.finish()
        self.assertContains(self.client.get(url), "Done today")

    # Workout of the day

    def test_wod_page_with_and_without_a_workout(self):
        url = reverse("programs:wod")
        self.assertContains(self.client.get(url), "has not been posted yet")
        wod = DailyWorkout.objects.create(
            date=self.today, title="Fran", rx_version="21-15-9", score_type="TIME"
        )
        tomorrow = self.today + timedelta(days=1)
        DailyWorkout.objects.create(date=tomorrow, title="Secret", rx_version="x")
        self.assertContains(self.client.get(url), "No scores yet")
        self.assertNotContains(self.client.get(url, {"date": tomorrow}), "Secret")
        self.assertContains(
            self.client.get(url, {"date": "2020-01-01"}), "no workout on that day"
        )
        self.assertContains(self.client.get(url, {"date": "x"}), "Fran")
        WODScore.objects.create(daily_workout=wod, member=self.member, score=245)
        self.login(self.member)
        response = self.client.get(url)
        self.assertContains(response, "4:05")
        self.assertContains(response, "Change your score")

    def test_wod_score_is_saved_once_and_checked(self):
        wod = DailyWorkout.objects.create(
            date=self.today,
            title="Fran",
            rx_version="x",
            score_type="TIME",
            time_cap=10,
        )
        url = reverse("programs:wod_score", args=[wod.pk])
        self.assert_login_needed(url)
        self.login(self.trainer)
        self.assertEqual(self.client.post(url, {"score": "4:00"}).status_code, 403)
        self.login(self.member)
        self.assertContains(self.client.get(url), "Post your score")
        for bad in ("fast", "4:75", "11:00", "0:00", ""):
            response = self.client.post(url, {"score": bad})
            self.assertIn("score", response.context["form"].errors)
        self.client.post(url, {"score": "4:30", "is_rx": "on"})
        response = self.client.post(url, {"score": "4:10"})
        self.assertRedirects(response, wod.get_absolute_url())
        score = wod.scores.get()
        self.assertEqual((score.score, score.is_rx), (250, False))
        self.assertContains(self.client.get(url), 'value="4:10"')

    def test_wod_score_in_reps_and_future_workout(self):
        wod = DailyWorkout.objects.create(
            date=self.today, title="Cindy", rx_version="x", score_type="REPS"
        )
        url = reverse("programs:wod_score", args=[wod.pk])
        self.login(self.member)
        for bad in ("12.5", "-3", "nan", "999999"):
            response = self.client.post(url, {"score": bad})
            self.assertIn("score", response.context["form"].errors, bad)
        self.client.post(url, {"score": "180"})
        self.assertEqual(wod.scores.get().score, 180)
        DailyWorkout.objects.update(date=self.today + timedelta(days=1))
        self.assertEqual(self.client.get(url).status_code, 404)

    # Generator

    def test_generator(self):
        url = reverse("programs:generator")
        self.assert_login_needed(url)
        self.login(self.trainer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.login(self.member)
        quads = MuscleGroup.objects.get(slug="quads")
        self.member.injuries.create(muscle_group=quads, pain_level=5)
        response = self.client.get(url)
        self.assertContains(response, "always count")
        self.assertIn(quads.pk, response.context["form"].initial["injuries"])
        data = {
            "goal": "GAIN_STRENGTH",
            "days": 5,
            "equipment": "FULL_GYM",
            "level": "BEGINNER",
            "minutes": 30,
        }
        errors = self.client.post(url, data).context["form"].errors
        self.assertEqual(set(errors), {"days", "minutes"})
        # The injury counts although its box is not ticked in this request.
        response = self.client.post(url, {**data, "days": 3, "minutes": 60})
        program = self.member.generated_programs.get()
        self.assertRedirects(response, program.get_absolute_url())
        lines = ProgramExercise.objects.filter(day__week__program=program)
        self.assertFalse(lines.filter(exercise__primary_muscle=quads).exists())
        self.assertFalse(lines.filter(exercise__synergists=quads).exists())

    def test_generator_reports_when_nothing_is_left(self):
        self.login(self.member)
        response = self.client.post(
            reverse("programs:generator"),
            {
                "goal": "GET_FIT",
                "days": 3,
                "equipment": "BODYWEIGHT",
                "level": "BEGINNER",
                "minutes": 45,
                "injuries": MuscleGroup.objects.values_list("pk", flat=True),
            },
        )
        self.assertContains(response, "not enough safe exercises")

    # Builder

    def builder_data(self, **changes):
        squat = Exercise.objects.get(slug="back-squat").pk
        data = {
            "title": "Coach plan",
            "summary": "Two days.",
            "goal": "BUILD_MUSCLE",
            "level": "BEGINNER",
            "duration_weeks": 2,
            "days_per_week": 2,
            "minutes_per_session": 60,
            "equipment": "FULL_GYM",
            "gender_focus": "ALL",
            "weeks-TOTAL_FORMS": 2,
            "weeks-INITIAL_FORMS": 0,
            "weeks-0-focus": "Start",
            "weeks-0-days-TOTAL_FORMS": 2,
            "weeks-0-days-INITIAL_FORMS": 0,
            "weeks-1-focus": "Rest up",
            "weeks-1-is_deload": "on",
            "weeks-1-repeat": "on",
        }
        for day in range(2):
            prefix = f"weeks-0-days-{day}"
            data |= {
                f"{prefix}-title": f"Day {day + 1}",
                f"{prefix}-exercises-TOTAL_FORMS": 1,
                f"{prefix}-exercises-INITIAL_FORMS": 0,
                f"{prefix}-exercises-0-exercise": squat,
                f"{prefix}-exercises-0-sets": 5,
                f"{prefix}-exercises-0-reps": "5",
                f"{prefix}-exercises-0-target_rir": 2,
                f"{prefix}-exercises-0-rest_seconds": 120,
            }
        return {**data, **changes}

    def test_builder_is_for_trainers(self):
        url = reverse("programs:builder")
        self.assert_login_needed(url)
        self.login(self.member)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.login(self.trainer)
        response = self.client.get(url)
        self.assertContains(response, 'name="weeks-0-days-2-exercises-0-exercise"')
        self.assertContains(response, "weeks-__w__-days-__d__-exercises-__e__-sets")

    def test_builder_saves_a_draft_then_publishes_it(self):
        url = reverse("programs:builder")
        self.login(self.trainer)
        response = self.client.post(url, self.builder_data())
        program = Program.objects.get(title="Coach plan")
        self.assertRedirects(response, program.get_absolute_url())
        self.assertEqual(program.author, self.trainer.user)
        self.assertFalse(program.is_published)
        deload = program.weeks.get(week_number=2)
        self.assertEqual(deload.days.count(), 2)
        self.assertEqual(deload.days.first().exercises.get().sets, 3)

        response = self.client.get(url, {"program": program.slug})
        self.assertContains(response, "Edit program")
        self.assertEqual(response.context["form"]["days_per_week"].value(), 2)
        weeks = response.context["plan"].weeks.forms
        self.assertEqual([week.initial["repeat"] for week in weeks], [False, True])
        data = self.builder_data(is_published="on", title="Coach plan 2")
        self.client.post(f"{url}?program={program.slug}", data)
        program.refresh_from_db()
        self.assertTrue(program.is_published)
        self.assertEqual(program.title, "Coach plan 2")
        self.assertEqual(Program.objects.count(), 1)

    def test_builder_refuses_incomplete_plans(self):
        url = reverse("programs:builder")
        self.login(self.trainer)
        cases = [
            ({"duration_weeks": 3}, "The plan has 2 weeks"),
            ({"days_per_week": 3}, "Week 1 has 2 training days"),
            ({"weeks-0-repeat": "on"}, "Week 1 needs its own days"),
            ({"weeks-0-days-1-exercises-TOTAL_FORMS": 0}, "has no exercises yet"),
            ({"weeks-0-days-0-title": ""}, "This field is required"),
            ({"weeks-0-days-0-exercises-0-exercise": ""}, "This field is required"),
            ({"weeks-0-days-0-exercises-0-exercise": "99999"}, "valid choice"),
            ({"weeks-0-days-0-exercises-0-sets": 50}, "Use 1 to 20 sets"),
            ({"days_per_week": 9}, "Choose 1 to 7 training days"),
            ({"duration_weeks": 0}, "Choose 1 to 16 weeks"),
            ({"minutes_per_session": 0}, "Choose 10 to 180 minutes"),
            ({"title": ""}, "This field is required"),
        ]
        for changes, text in cases:
            with self.subTest(changes=changes):
                response = self.client.post(url, self.builder_data(**changes))
                self.assertContains(response, text)
        self.assertFalse(Program.objects.exists())

    def test_builder_does_not_open_someone_elses_program(self):
        program = make_program(make_trainer().user)
        self.login(self.trainer)
        url = f"{reverse('programs:builder')}?program={program.slug}"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.builder_data()).status_code, 404)

    # Admin and demo

    def test_admin_lists_open(self):
        make_program(self.trainer.user)
        admin = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        for model in (
            "program",
            "programcategory",
            "programweek",
            "programday",
            "programexercise",
            "programenrollment",
            "dailyworkout",
            "wodscore",
        ):
            url = reverse(f"admin:programs_{model}_changelist")
            self.assertEqual(self.client.get(url, {"q": "a"}).status_code, 200)

    def test_demo_loads_twice(self):
        ctx = SimpleNamespace(
            trainers=[self.trainer, make_trainer()],
            members=[self.member, *(make_member() for _ in range(7))],
        )
        demo.load(ctx)
        counts = (Program.objects.count(), WODScore.objects.count())
        demo.load(ctx)
        self.assertEqual(counts, (Program.objects.count(), WODScore.objects.count()))
        self.assertIsNotNone(self.member.enrollments.get().today_workout())
        for program in Program.objects.filter(is_published=True):
            response = self.client.get(program.get_absolute_url())
            self.assertEqual(response.status_code, 200)
