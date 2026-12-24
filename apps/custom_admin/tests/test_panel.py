"""The buttons of the panel: tasks, cards, search, lists and forms."""

from django.contrib.admin.models import LogEntry
from django.test import TestCase
from django.urls import reverse

from apps.administration.models import ReportExport
from apps.administration.services import log_action
from apps.core.models import FAQ
from apps.core.testing import make_branch, make_user
from apps.custom_admin.models import PanelLayout, Task

from .test_access import make_admin
from .test_sales import read_csv, real_member, sell

HTMX = {"HX-Request": "true"}


class PanelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.boss = make_admin()

    def setUp(self):
        self.client.force_login(self.boss)

    # Tasks

    def test_tasks_can_be_added_ticked_and_deleted(self):
        add = reverse("admin:task_add")
        card = self.client.post(add, {"title": "Call the plumber"}, headers=HTMX)
        self.assertContains(card, "Call the plumber")
        self.assertContains(card, "1 of 1 remaining")
        self.assertNotContains(card, "<html")
        task = Task.objects.get(owner=self.boss)
        change = reverse("admin:task_change", args=[task.pk])
        self.assertContains(self.client.post(change, headers=HTMX), "0 of 1 remaining")
        self.assertContains(self.client.post(change, headers=HTMX), "1 of 1 remaining")
        self.client.post(change, {"action": "delete"}, headers=HTMX)
        self.assertFalse(Task.objects.exists())

    def test_tasks_work_without_javascript_and_say_what_is_wrong(self):
        add = reverse("admin:task_add")
        self.assertRedirects(
            self.client.post(add, {"title": "Order towels"}), "/admin/"
        )
        self.assertEqual(Task.objects.count(), 1)
        for title in ("", "x" * 121):
            page = self.client.post(add, {"title": title}, follow=True)
            self.assertContains(page, "Write the task first")
            card = self.client.post(add, {"title": title}, headers=HTMX)
            self.assertContains(card, "Write the task first")
        self.assertEqual(Task.objects.count(), 1)

    def test_nobody_touches_the_tasks_of_others(self):
        task = Task.objects.create(owner=make_admin(), title="Secret plan")
        self.assertNotContains(self.client.get("/admin/"), "Secret plan")
        change = reverse("admin:task_change", args=[task.pk])
        self.assertEqual(self.client.post(change).status_code, 404)
        self.assertEqual(self.client.get(change).status_code, 405)

    # Cards

    def test_cards_can_be_taken_away_and_put_back(self):
        url = reverse("admin:cards")
        self.client.post(url, {"card": "stock"})
        page = self.client.get("/admin/")
        self.assertNotIn("stock", [card["key"] for card in page.context["cards"]])
        self.assertEqual(page.context["missing"], [("stock", "Low stock")])
        other = make_admin()
        self.client.force_login(other)
        self.assertEqual(self.client.get("/admin/").context["missing"], [])
        self.client.force_login(self.boss)
        self.client.post(url, {"card": "stock", "show": "1"})
        self.assertEqual(self.client.get("/admin/").context["missing"], [])
        self.assertEqual(self.client.post(url, {"card": "x"}).status_code, 404)
        self.assertEqual(PanelLayout.objects.get(user=self.boss).hidden, [])

    def test_latest_changes_are_written_for_people(self):
        log_action("CREATE", "CommissionRule", 1, {"applies_to": "PT"})
        log_action("EXPORT", "NoSuchTable", 1, {})
        page = self.client.get("/admin/")
        self.assertContains(page, "created commission rule")
        self.assertContains(page, "exported NoSuchTable")

    # Search

    def test_search_finds_people_sales_and_pages(self):
        member = real_member(make_branch(), first_name="Asha", last_name="Rao")
        payment = sell(member, 1180)
        url = reverse("admin:search")
        page = self.client.get(url, {"q": "Asha Rao"})
        found = {table["name"] for table in page.context["found"]}
        self.assertLessEqual({"users", "member profiles", "payments"}, found)
        link = reverse("admin:billing_payment_change", args=[payment.pk])
        self.assertContains(page, link)
        page = self.client.get(url, {"q": "payroll"})
        self.assertContains(page, reverse("admin:report_payroll"))
        page = self.client.get(url, {"q": "<b>zzz"})
        self.assertContains(page, "Nothing found")
        self.assertNotContains(page, "<b>zzz")
        self.assertContains(self.client.get(url), "Type a name")

    # Tables

    def test_a_record_can_be_added_changed_and_deleted(self):
        base = "admin:core_faq"
        data = {
            "question": "Is there parking?",
            "answer": "Yes.",
            "category": (
                FAQ._meta.get_field("category").choices[0][0]
                if FAQ._meta.get_field("category").choices
                else "General"
            ),
            "order": 1,
            "is_published": "on",
            "is_active": "on",
        }
        add = reverse(f"{base}_add")
        self.assertContains(self.client.post(add, {}), "errornote")
        listing = reverse(f"{base}_changelist")
        self.assertRedirects(self.client.post(add, data), listing)
        question = FAQ.objects.get(question="Is there parking?")
        change = reverse(f"{base}_change", args=[question.pk])
        self.assertContains(self.client.get(change), "Is there parking?")
        self.client.post(change, {**data, "answer": "Yes, 40 places."})
        question.refresh_from_db()
        self.assertEqual(question.answer, "Yes, 40 places.")
        history = reverse(f"{base}_history", args=[question.pk])
        self.assertContains(self.client.get(history), "Changed Answer")
        delete = reverse(f"{base}_delete", args=[question.pk])
        self.assertContains(self.client.get(delete), "Are you sure")
        self.assertRedirects(self.client.post(delete, {"post": "yes"}), listing)
        self.assertFalse(FAQ.objects.filter(pk=question.pk).exists())
        self.assertEqual(LogEntry.objects.filter(user=self.boss).count(), 3)

    def test_chosen_rows_can_be_exported(self):
        branch = make_branch()
        real_member(branch, first_name="=HYPERLINK(1)", last_name="Rao")
        real_member(branch, "ravi@gym.test", first_name="Ravi")
        url = reverse("admin:accounts_user_changelist")
        chosen = [self.boss.__class__.objects.get(email="asha@gym.test").pk]
        data = {"action": "export_csv", "_selected_action": chosen}
        answer = self.client.post(url, data)
        self.assertEqual(answer["Content-Type"], "text/csv; charset=utf-8")
        rows = read_csv(answer)
        self.assertEqual(len(rows), 1)
        text = " ".join(rows[0].values())
        self.assertIn("asha@gym.test", text)
        self.assertFalse(any(v.startswith("=") for v in rows[0].values()))
        self.assertNotIn("password", " ".join(rows[0]).lower())
        export = ReportExport.objects.get()
        self.assertEqual(
            (export.requested_by, export.report_type), (self.boss, "accounts.User")
        )

    def test_export_of_every_table(self):
        """A column that cannot be written would only show when somebody needs it."""
        from django.contrib import admin

        make_user()
        for model in admin.site._registry:
            keys = list(model._default_manager.values_list("pk", flat=True)[:3])
            if not keys:
                continue
            base = f"admin:{model._meta.app_label}_{model._meta.model_name}"
            data = {"action": "export_csv", "_selected_action": keys}
            with self.subTest(table=model._meta.label):
                answer = self.client.post(reverse(f"{base}_changelist"), data)
                self.assertEqual(len(read_csv(answer)), len(keys))

    def test_people_are_chosen_with_a_search_box(self):
        member = real_member(make_branch(), first_name="Asha", last_name="Rao")
        query = {"app_label": "billing", "model_name": "payment"}
        url = reverse("admin:autocomplete")
        answer = self.client.get(url, {**query, "field_name": "member", "term": "Rao"})
        ids = [row["id"] for row in answer.json()["results"]]
        self.assertEqual(ids, [str(member.pk)])
