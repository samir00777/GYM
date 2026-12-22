from django.test import TestCase
from django.urls import reverse


class CoreViewTests(TestCase):
    def test_home_returns_200(self):
        self.assertEqual(self.client.get(reverse("core:home")).status_code, 200)

    def test_home_uses_base_template(self):
        response = self.client.get(reverse("core:home"))
        self.assertTemplateUsed(response, "core/home.html")
        self.assertTemplateUsed(response, "base.html")

    def test_unknown_url_returns_404(self):
        self.assertEqual(self.client.get("/no-such-page/").status_code, 404)

    def test_admin_requires_login(self):
        self.assertEqual(self.client.get("/admin/").status_code, 302)
