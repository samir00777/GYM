"""Door rules for closed accounts, unknown codes and a counter that ran out."""

from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.attendance import services
from apps.core.testing import give_membership, make_member


class DoorRuleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = make_member()

    def test_closed_account(self):
        give_membership(self.member)
        self.member.user.is_active = False
        with self.assertRaisesMessage(ValidationError, "account is closed"):
            services.check_in_member(self.member, self.member.branch, "QR")

    def test_unknown_code(self):
        with self.assertRaisesMessage(ValidationError, "No member has this code"):
            services.check_in_code("GF-000000", self.member.branch)

    def test_wrong_pin_while_the_counter_runs_out(self):
        with (
            mock.patch("apps.attendance.services.cache.incr", side_effect=ValueError),
            self.assertRaises(ValidationError),
        ):
            services.member_for_pin(self.member.member_code, "0000")
