from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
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
from apps.members import services
from apps.members.forms import (
    SCREENING_QUESTIONS,
    FitnessGoalForm,
    HealthDeclarationForm,
    MemberNoteForm,
    MemberProfileForm,
)
from apps.members.models import FitnessGoal, HealthDeclaration, MemberProfile


def make_goal(member, **fields):
    defaults = {
        "goal_type": "WEIGHT",
        "start_value": Decimal(80),
        "target_value": Decimal(70),
        "unit": "kg",
        "target_date": timezone.localdate() + timedelta(days=60),
    }
    return FitnessGoal.objects.create(member=member, **{**defaults, **fields})


def health_answers(**changes):
    data = {
        **{key: "no" for key in SCREENING_QUESTIONS},
        "waiver_accepted": "on",
        "consent": "on",
        "signed_name": "Asha Rao",
    }
    data.update(changes)
    return {key: value for key, value in data.items() if value is not None}


class MembersModelTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.member = make_member(height_cm=170, weight_kg=80)
        self.user = self.member.user

    # Profile

    def test_signup_makes_one_profile_with_code_and_token(self):
        self.assertEqual(self.member.member_code, f"GF-{self.member.pk:06d}")
        self.assertTrue(self.member.qr_token)
        self.user.save()
        self.assertEqual(MemberProfile.objects.filter(user=self.user).count(), 1)
        self.assertFalse(
            MemberProfile.objects.filter(user=make_user("FRONT_DESK")).exists()
        )

    def test_bmi_needs_height_and_weight(self):
        self.assertEqual(self.member.bmi(), Decimal("27.7"))
        self.member.weight_kg = None
        self.assertIsNone(self.member.bmi())

    def test_qr_svg_changes_with_the_text(self):
        svg = services.generate_qr_svg(self.member.qr_token)
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn('fill="white"', svg)
        self.assertNotEqual(svg, services.generate_qr_svg("something else"))

    def test_save_profile_records_new_weight_once_a_day(self):
        self.member.weight_kg = Decimal("79.5")
        services.save_profile(self.member, date_of_birth=None, gender="F")
        self.member.weight_kg = Decimal("79")
        services.save_profile(self.member, date_of_birth=None, gender="F")
        self.assertEqual(self.member.measurements.get().weight_kg, Decimal("79"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.gender, "F")
        self.assertEqual(self.user.home_branch, self.member.branch)

    # Goals

    def test_goal_percent_works_in_both_directions(self):
        down = make_goal(self.member, current_value=Decimal(75))
        up = make_goal(
            self.member,
            goal_type="LIFT",
            start_value=Decimal(60),
            target_value=Decimal(100),
            current_value=Decimal(70),
        )
        self.assertEqual((down.progress_percent(), up.progress_percent()), (50, 25))
        up.achieved = True
        self.assertEqual(up.progress_percent(), 100)

    def test_weight_goal_follows_the_newest_measurement(self):
        make_goal(self.member)
        self.member.measurements.create(
            date=self.today - timedelta(days=10), weight_kg=90
        )
        self.assertEqual(services.goals_with_progress(self.member)[0].percent, 0)
        self.member.measurements.create(date=self.today, weight_kg=Decimal(76))
        goal = services.goals_with_progress(self.member)[0]
        self.assertEqual((goal.current_value, goal.percent), (Decimal(76), 40))

    def test_visit_goal_counts_days_not_check_ins(self):
        make_goal(
            self.member,
            goal_type="VISITS",
            start_value=0,
            target_value=10,
            unit="visits",
        )
        for _ in range(2):
            self.member.checkins.create(branch=self.member.branch, method="QR")
        goal = services.goals_with_progress(self.member)[0]
        self.assertEqual((goal.current_value, goal.percent), (1, 10))

    def test_goal_form_rules(self):
        data = {
            "goal_type": "WEIGHT",
            "start_value": 80,
            "target_value": 70,
            "target_date": self.today + timedelta(days=30),
        }
        form = FitnessGoalForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["unit"], "kg")
        for changes, field in (
            ({"target_date": self.today}, "target_date"),
            ({"target_value": 80}, "target_value"),
            ({"goal_type": "LIFT"}, "target_value"),
            ({"goal_type": "BODY_FAT"}, "target_value"),
            ({"goal_type": "OTHER"}, "unit"),
        ):
            self.assertIn(field, FitnessGoalForm({**data, **changes}).errors)

    # Forms

    def test_profile_form_limits(self):
        data = {
            "goal": "GET_FIT",
            "experience_level": "BEGINNER",
            "height_cm": 20,
            "weight_kg": 900,
            "emergency_phone": "12",
        }
        form = MemberProfileForm(data, instance=self.member)
        self.assertFalse(form.is_valid())
        self.assertEqual(
            set(form.errors), {"height_cm", "weight_kg", "emergency_phone"}
        )

    def test_note_form_refuses_blank_text(self):
        self.assertFalse(MemberNoteForm({"note": "  \n "}).is_valid())

    # Health declaration

    def test_declaration_flags_risk_and_keeps_consent(self):
        form = HealthDeclarationForm(health_answers(chest_pain="yes"))
        self.assertTrue(form.is_valid(), form.errors)
        form.instance.member = self.member
        declaration = form.save()
        self.assertTrue(declaration.requires_doctor_clearance())
        self.assertEqual(declaration.answers["chest_pain"], "yes")
        self.assertTrue(declaration.answers["consent_to_store"])

    def test_declaration_needs_answers_waiver_consent_and_own_name(self):
        self.user.first_name, self.user.last_name = "Asha", "Rao"
        for changes, field in (
            ({"heart": None}, "heart"),
            ({"waiver_accepted": None}, "waiver_accepted"),
            ({"consent": None}, "consent"),
            ({"signed_name": "Someone Else"}, "signed_name"),
        ):
            form = HealthDeclarationForm(health_answers(**changes), user=self.user)
            self.assertIn(field, form.errors)
        self.assertTrue(
            HealthDeclarationForm(
                health_answers(signed_name=" asha  rao"), user=self.user
            ).is_valid()
        )

    def test_declaration_expires_after_a_year(self):
        old = HealthDeclaration.objects.create(
            member=self.member,
            waiver_accepted=True,
            signed_name="A",
            signed_at=timezone.now() - timedelta(days=366),
        )
        self.assertIsNone(services.current_declaration(self.member))
        old.signed_at = timezone.now()
        old.save()
        self.assertEqual(services.current_declaration(self.member), old)

    # Membership card

    def test_membership_states(self):
        def state():
            return services.membership_summary(self.member)["state"]

        self.assertEqual(state(), "none")
        subscription = give_membership(
            self.member, status="PENDING", end_date=self.today + timedelta(days=10)
        )
        self.assertEqual(state(), "pending")
        subscription.status = "ACTIVE"
        subscription.save()
        summary = services.membership_summary(self.member)
        self.assertEqual((summary["state"], summary["days"]), ("active", "10"))
        self.assertTrue(summary["ending"])
        give_membership(
            self.member,
            start_date=self.today + timedelta(days=11),
            end_date=self.today + timedelta(days=41),
        )
        self.assertFalse(services.membership_summary(self.member)["ending"])
        subscription.freeze(self.today, 5)
        self.assertEqual(state(), "frozen")
        subscription.delete()
        self.assertEqual(state(), "upcoming")
        self.member.subscriptions.update(
            start_date=self.today - timedelta(days=40),
            end_date=self.today - timedelta(days=10),
        )
        self.assertEqual(state(), "ended")

    # Today's workout

    def make_program(self, days=3):
        from apps.exercises.models import Exercise, MuscleGroup
        from apps.programs.models import (
            Program,
            ProgramDay,
            ProgramExercise,
            ProgramWeek,
        )

        program = Program.objects.create(
            title="Base",
            slug="base",
            goal="GET_FIT",
            level="BEGINNER",
            days_per_week=days,
            duration_weeks=2,
            summary="Text",
            is_published=True,
        )
        week = ProgramWeek.objects.create(program=program, week_number=1)
        day = ProgramDay.objects.create(week=week, day_number=1, title="Full body A")
        muscle = MuscleGroup.objects.create(
            name="Test muscle", slug="test-muscle", body_region="LOWER"
        )
        for number in range(6):
            ProgramExercise.objects.create(
                day=day,
                exercise=Exercise.objects.create(
                    name=f"Move {number}", slug=f"move-{number}", primary_muscle=muscle
                ),
                sets=3,
            )
        return program

    def test_workout_card_states(self):
        def summary():
            return services.workout_summary(self.member)

        self.assertEqual(summary()["state"], "none")
        enrollment = self.member.enrollments.create(program=self.make_program())
        card = summary()
        self.assertEqual((card["state"], card["day"].title), ("workout", "Full body A"))
        self.assertEqual((len(card["plan"]), card["more"]), (5, 1))
        self.assertFalse(card["has_swaps"])
        self.assertEqual(card["total_sets"], 18)
        for offset, state in ((-1, "starts"), (1, "rest"), (14, "finished")):
            enrollment.start_date = self.today - timedelta(days=offset)
            enrollment.save()
            self.assertEqual(summary()["state"], state)
        enrollment.start_date = self.today - timedelta(days=1)
        self.assertEqual(
            services.next_training_date(enrollment), self.today + timedelta(days=1)
        )
        # An injury counts here too, just as it does in the workout itself.
        enrollment.start_date = self.today
        enrollment.save()
        muscle = card["plan"][0]["exercise"].primary_muscle
        injury = self.member.injuries.create(muscle_group=muscle, pain_level=5)
        card = summary()
        self.assertEqual((card["plan"], card["more"], card["total_sets"]), ([], 0, 0))
        self.client.force_login(self.member.user)
        page = self.client.get("/members/")
        self.assertContains(page, "Every exercise today loads your injury")
        self.assertNotContains(page, "Start this workout")
        injury.resolve()
        session = self.member.workout_sessions.create(title="Legs")
        self.assertEqual(summary()["state"], "running")
        session.finish()
        self.assertEqual(summary()["state"], "done")

    # Data rights

    def test_export_holds_own_data_and_no_secrets(self):
        give_membership(self.member)
        make_goal(self.member)
        self.member.notes.create(note="Staff only text")
        other = make_member()
        make_goal(other, unit="other-members-goal")
        data = services.export_member_data(self.member)
        text = str(data)
        self.assertEqual(data["account"]["email"], self.user.email)
        self.assertEqual(len(data["fitness_goals"]), 1)
        self.assertEqual(data["subscriptions"][0]["status"], "Active")
        for secret in (
            self.member.qr_token,
            self.user.password,
            "Staff only text",
            "other-members-goal",
        ):
            self.assertNotIn(secret, text)

    def test_anonymise_removes_the_person_and_keeps_the_invoice(self):
        from apps.billing.models import Invoice, Payment
        from apps.enquiries.models import Enquiry

        self.user.phone = "9876543210"
        self.user.save()
        payment = Payment.objects.create(
            member=self.member, purpose="MEMBERSHIP", amount=1180, status="PAID"
        )
        invoice = Invoice.objects.create(
            payment=payment, taxable_amount=1000, gst_amount=180
        )
        subscription = give_membership(self.member, plan=make_plan())
        make_goal(self.member)
        self.member.workout_sessions.create(title="Legs")
        self.member.checkins.create(branch=self.member.branch, method="QR")
        lead = Enquiry.objects.create(
            name="Asha", phone="9876543210", branch=self.member.branch
        )
        trainer = make_trainer(self.member.branch)
        trainer.reviews.create(member=self.member, rating=4, comment="I am Asha")
        old_email, old_token = self.user.email, self.member.qr_token
        self.member.company_name = "Sample Works"
        self.member.save()

        services.anonymise_member(self.member)

        user = type(self.user).objects.get(pk=self.user.pk)
        member = user.member_profile
        self.assertFalse(user.is_active)
        self.assertFalse(user.check_password(PASSWORD))
        self.assertNotIn(old_email, (user.email, user.phone))
        self.assertNotEqual(member.qr_token, old_token)
        self.assertIsNone(member.weight_kg)
        self.assertEqual(member.company_name, "")
        self.assertFalse(member.goals.exists() or member.workout_sessions.exists())
        self.assertEqual(member.checkins.count(), 1)
        self.assertEqual(Invoice.objects.get(pk=invoice.pk).payment.member, member)
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, "CANCELLED")
        lead.refresh_from_db()
        self.assertEqual((lead.name, lead.phone), ("Deleted visitor", ""))
        self.assertEqual(trainer.reviews.get().comment, "")

    def test_deletion_frees_future_bookings(self):
        from apps.classes.models import ClassSession, ClassType, Studio

        starts_at = timezone.now() + timedelta(days=2)
        branch = make_branch()
        session = ClassSession.objects.create(
            class_type=ClassType.objects.create(name="Spin", slug="spin"),
            studio=Studio.objects.create(branch=branch, name="One", capacity=1),
            trainer=make_trainer(branch),
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=1),
            capacity=1,
        )
        session.bookings.create(member=self.member)
        services.anonymise_member(self.member)
        self.assertEqual(session.spots_left(), 1)
