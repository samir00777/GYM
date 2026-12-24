"""Who may open the panel, and that every link in it leads somewhere."""

from django.contrib import admin
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import TwoFactorDevice
from apps.core.testing import PASSWORD, make_branch, make_user
from apps.custom_admin.menu import MENU

LOGIN = "/admin/login/"
PAGES = (
    "index",
    "sales",
    "search",
    "report_attendance",
    "report_retention",
    "report_payroll",
)
REPORTS = ("sales", "attendance", "retention", "payroll")
ACTIONS = ("task_add", "cards", "samples")


def make_admin(**fields):
    fields = {"is_staff": True, "is_superuser": True, **fields}
    return make_user("ADMIN", **fields)


def every_address() -> list[str]:
    exports = [reverse("admin:report_export", args=[name]) for name in REPORTS]
    return [reverse(f"admin:{name}") for name in PAGES] + exports


class AccessTests(TestCase):
    def test_visitors_are_sent_to_the_sign_in_page(self):
        for url in every_address():
            with self.subTest(url=url):
                answer = self.client.get(url)
                self.assertRedirects(
                    answer, f"{LOGIN}?next={url}", fetch_redirect_response=False
                )
        for name in ACTIONS:
            self.assertEqual(
                self.client.post(reverse(f"admin:{name}")).status_code, 302
            )

    def test_only_administrators_get_in(self):
        branch = make_branch()
        for role in ("MEMBER", "TRAINER", "FRONT_DESK", "BRANCH_MANAGER"):
            # Even with the staff flag of Django the figures stay closed.
            for flag in (False, True):
                user = make_user(role, home_branch=branch, is_staff=flag)
                self.client.force_login(user)
                for url in every_address():
                    with self.subTest(role=role, flag=flag, url=url):
                        answer = self.client.get(url, follow=True)
                        self.assertEqual(answer.status_code, 403)
        self.client.force_login(make_admin())
        for url in every_address():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_sign_in_page(self):
        page = self.client.get(LOGIN)
        self.assertContains(page, "Forgot password?")
        self.assertNotContains(page, "Sign up")
        boss = make_admin()
        data = {"username": boss.email, "password": "wrong"}
        page = self.client.post(LOGIN, data)
        self.assertContains(page, "alert")
        self.assertNotIn("_auth_user_id", self.client.session)
        data["password"] = PASSWORD
        self.assertRedirects(self.client.post(LOGIN, data), "/admin/")
        self.assertRedirects(self.client.get(LOGIN), "/admin/")

    def test_sign_in_goes_on_to_the_wanted_page_of_this_site_only(self):
        boss = make_admin()
        data = {"username": boss.email, "password": PASSWORD}
        sales = reverse("admin:sales")
        for wanted, arrives in ((sales, sales), ("https://evil.example/", "/admin/")):
            with self.subTest(wanted=wanted):
                self.client.logout()
                answer = self.client.post(LOGIN, {**data, "next": wanted})
                self.assertRedirects(answer, arrives)

    def test_a_member_who_signs_in_here_gets_no_panel(self):
        member = make_user()
        data = {"username": member.email, "password": PASSWORD}
        answer = self.client.post(LOGIN, data, follow=True)
        self.assertContains(answer, member.email, status_code=403)
        self.assertContains(answer, "cannot open the admin panel", status_code=403)

    def test_a_logged_in_member_can_change_to_the_admin_account(self):
        self.client.force_login(make_user())
        page = self.client.get("/admin/", follow=True)
        self.assertContains(page, "Sign in here with an admin", status_code=403)
        boss = make_admin()
        page = self.client.post(LOGIN, {"username": boss.email, "password": "wrong"})
        self.assertContains(page, "cannot open the admin panel")
        data = {"username": boss.email, "password": PASSWORD}
        self.assertRedirects(self.client.post(LOGIN, data), "/admin/")
        self.assertEqual(self.client.get("/admin/").context["user"], boss)

    def test_changing_to_an_admin_with_two_step_login_asks_for_the_code(self):
        self.client.force_login(make_user())
        boss = make_admin()
        TwoFactorDevice.objects.create(user=boss, confirmed_at=timezone.now())
        data = {"username": boss.email, "password": PASSWORD}
        answer = self.client.post(LOGIN, data)
        self.assertRedirects(answer, reverse("accounts:two_factor_verify"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logging_out_of_the_wrong_account_leads_back_here(self):
        self.client.force_login(make_user())
        out = self.client.post(reverse("accounts:logout"), {"next": LOGIN})
        self.assertRedirects(out, LOGIN)

    def test_logging_out_needs_a_click(self):
        self.client.force_login(make_admin())
        out = reverse("admin:logout")
        self.assertEqual(self.client.get(out).status_code, 405)
        self.assertRedirects(self.client.post(out), LOGIN)
        self.assertEqual(self.client.get("/admin/").status_code, 302)


class MenuTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.boss = make_admin()

    def setUp(self):
        self.client.force_login(self.boss)
        self.menu = self.client.get("/admin/").context["panel_menu"]

    def test_every_table_has_exactly_one_place(self):
        labels = [
            item["label"]
            for group in self.menu
            for item in group["items"]
            if "label" in item
        ]
        tables = {model._meta.label for model in admin.site._registry}
        self.assertEqual(sorted(labels), sorted(tables))
        self.assertEqual([g["name"] for g in self.menu], [name for name, _, _ in MENU])

    def test_every_link_opens(self):
        for group in self.menu:
            for item in group["items"]:
                with self.subTest(group=group["name"], item=item["name"]):
                    self.assertEqual(self.client.get(item["url"]).status_code, 200)

    def test_the_open_page_is_marked(self):
        url = reverse("admin:billing_payment_changelist")
        page = self.client.get(url)
        marked = [
            (group["name"], item["name"])
            for group in page.context["panel_menu"]
            for item in group["items"]
            if item["active"]
        ]
        self.assertEqual(marked, [("Sales", "Payments")])
        self.assertContains(page, 'aria-current="page"')

    def test_the_panel_is_english_also_after_reading_the_site_in_hindi(self):
        self.client.cookies["django_language"] = "hi"
        page = self.client.get(reverse("admin:billing_payment_changelist"))
        self.assertContains(page, "Search")
        self.assertNotRegex(page.content.decode(), "[\u0900-\u097f]")
