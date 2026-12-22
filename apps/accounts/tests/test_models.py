from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import EmailVerificationToken
from apps.core.testing import make_user

User = get_user_model()


class AccountsModelTests(TestCase):
    def test_create_user_by_email(self):
        user = User.objects.create_user("Asha@Example.com", "Strong#Pass123")
        self.assertEqual(user.email, "asha@example.com")
        self.assertTrue(user.check_password("Strong#Pass123"))
        self.assertRaises(ValueError, User.objects.create_user, "")

    def test_superuser_is_an_admin(self):
        user = User.objects.create_superuser("boss@example.com", "Strong#Pass123")
        self.assertTrue(user.is_superuser and user.is_staff and user.is_staff_role())
        self.assertEqual(user.role, "ADMIN")

    def test_roles_and_profiles(self):
        member, trainer, desk = (
            make_user(),
            make_user("TRAINER"),
            make_user("FRONT_DESK"),
        )
        self.assertTrue(member.is_member() and member.member_profile)
        self.assertTrue(trainer.is_trainer() and trainer.trainer_profile)
        self.assertTrue(desk.is_staff_role())
        self.assertFalse(hasattr(desk, "member_profile"))

    def test_age_before_and_after_birthday(self):
        user = User(date_of_birth=date(2000, 6, 15))
        for today, age in ((date(2026, 6, 14), 25), (date(2026, 6, 15), 26)):
            with patch("django.utils.timezone.localdate", return_value=today):
                self.assertEqual(user.age(), age)
        self.assertIsNone(User().age())

    def test_token_expires_after_two_days(self):
        token = EmailVerificationToken.objects.create(user=make_user())
        self.assertFalse(token.is_expired())
        token.created_at = timezone.now() - timedelta(days=2, minutes=1)
        self.assertTrue(token.is_expired())
