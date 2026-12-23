import json
import tempfile

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.forms import form_stamp
from apps.core.models import FAQ, CareerOpening, ContactMessage, Testimonial
from apps.core.testing import make_branch, make_member, make_trainer, make_user


class CoreViewTests(TestCase):
    def test_home_returns_200(self):
        self.assertEqual(self.client.get(reverse("core:home")).status_code, 200)

    def test_home_uses_base_template(self):
        response = self.client.get(reverse("core:home"))
        self.assertTemplateUsed(response, "core/home.html")
        self.assertTemplateUsed(response, "base.html")

    def test_home_shows_real_counts(self):
        make_member()
        make_trainer()
        stats = self.client.get(reverse("core:home")).context["stats"]
        self.assertEqual(stats, {"members": 1, "trainers": 1, "branches": 2})

    def test_photo_credits_name_the_photographers(self):
        response = self.client.get(reverse("core:photo_credits"))
        for photo in response.context["photos"]:
            self.assertContains(response, photo.author)
            self.assertContains(response, photo.source)

    def test_example_photos_are_marked(self):
        """A visitor must not think that a stock photo shows the branch."""
        branch = make_branch(name="Powai")
        for url in (reverse("core:branches"), branch.get_absolute_url()):
            self.assertContains(self.client.get(url), "Example photo")
        branch.cover = "branches/powai.jpg"
        branch.save()
        page = self.client.get(branch.get_absolute_url())
        self.assertNotContains(page, "Example photo")

    def test_background_video_can_be_stopped(self):
        page = self.client.get(reverse("core:home"))
        self.assertContains(page, "training.mp4")
        self.assertContains(page, "Pause the background video")
        self.assertNotContains(page, "autoplay")

    def test_dashboards_have_the_moving_background(self):
        for role, name in [
            ("MEMBER", "members:dashboard"),
            ("TRAINER", "trainers:dashboard"),
            ("ADMIN", "administration:dashboard"),
        ]:
            self.client.force_login(make_user(role))
            page = self.client.get(reverse(name))
            self.assertContains(page, "data-backdrop", count=1, msg_prefix=role)

    def test_unknown_url_returns_404(self):
        response = self.client.get("/no-such-page/")
        self.assertContains(response, "We cannot find that page", status_code=404)

    def test_admin_requires_login(self):
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_information_pages_open_empty_and_filled(self):
        names = ["about", "faq", "careers", "stories", "contact", "branches", "offline"]
        for name in names:
            self.assertEqual(
                self.client.get(reverse(f"core:{name}")).status_code, 200, name
            )
        FAQ.objects.create(category="Plans", question="Can I freeze?", answer="Yes.")
        CareerOpening.objects.create(title="Yoga coach", description="Teach.")
        CareerOpening.objects.create(
            title="Closed job", description="Old.", is_open=False
        )
        Testimonial.objects.create(name="Asha", story="Stronger.", is_published=True)
        Testimonial.objects.create(name="Hidden", story="Not yet.")
        self.assertContains(self.client.get(reverse("core:faq")), "Can I freeze?")
        careers = self.client.get(reverse("core:careers"))
        self.assertContains(careers, "Yoga coach")
        self.assertNotContains(careers, "Closed job")
        self.assertNotContains(self.client.get(reverse("core:stories")), "Hidden")

    def test_branch_search_and_partial(self):
        make_branch(name="Andheri West", city="Mumbai", area="Andheri")
        make_branch(name="Koramangala", city="Bengaluru")
        response = self.client.get(reverse("core:branches"), {"q": "mumbai"})
        self.assertContains(response, "Andheri West")
        self.assertNotContains(response, "Koramangala")
        partial = self.client.get(
            reverse("core:branches"), {"q": "nowhere"}, headers={"HX-Request": "true"}
        )
        self.assertContains(partial, "No branch matches")
        self.assertNotContains(partial, "<html")

    def test_branch_page_has_structured_data(self):
        branch = make_branch(latitude="12.971900", longitude="77.641200")
        response = self.client.get(branch.get_absolute_url())
        self.assertEqual(response.context["structured_data"]["@type"], "ExerciseGym")
        self.assertEqual(self.client.get("/branches/missing/").status_code, 404)

    def test_contact_form(self):
        url = reverse("core:contact")
        data = {
            "name": "Asha",
            "email": "a@example.com",
            "phone": "98765 43210",
            "topic": "PAYMENT",
            "message": "Hi",
            "opened": form_stamp(10),
        }
        self.assertContains(self.client.post(url, {**data, "phone": "123"}), "10-digit")
        self.assertContains(self.client.post(url, {}), "This field is required.")
        page = self.client.post(url, data, follow=True)
        message = ContactMessage.objects.get()
        self.assertEqual((message.phone, message.topic), ("9876543210", "PAYMENT"))
        self.assertRegex(message.reference, "^MSG-[0-9A-F]{6}$")
        self.assertContains(page, message.reference)
        self.assertNotContains(self.client.get(url), message.reference)

    def test_contact_link_chooses_topic_and_branch(self):
        branch = make_branch()
        url = reverse("core:contact")
        form = self.client.get(url, {"topic": "franchise", "branch": branch.pk})
        self.assertContains(form, "opening a franchise in")
        self.assertContains(form, '<option value="FRANCHISE" selected>')
        self.assertContains(form, f'<option value="{branch.pk}" selected>')
        for wrong in ({"topic": "x", "branch": "x"}, {"branch": "999"}):
            self.assertEqual(self.client.get(url, wrong).status_code, 200)

    def test_contact_honeypot_drops_spam(self):
        data = {
            "name": "Bot",
            "email": "b@example.com",
            "topic": "OTHER",
            "message": "Buy",
            "website": "spam",
            "opened": form_stamp(10),
        }
        page = self.client.post(reverse("core:contact"), data, follow=True)
        self.assertContains(page, "MSG-")
        self.assertFalse(ContactMessage.objects.exists())

    def test_app_files(self):
        manifest = json.loads(self.client.get(reverse("core:manifest")).content)
        self.assertEqual(manifest["display"], "standalone")
        worker = self.client.get(reverse("core:service_worker"))
        self.assertEqual(worker["Content-Type"], "text/javascript")
        self.assertEqual(
            self.client.get(reverse("core:healthcheck")).json(), {"status": "ok"}
        )
        self.assertContains(self.client.get(reverse("core:robots")), "Sitemap: http")
        make_branch(slug="in-sitemap")
        self.assertContains(self.client.get("/sitemap.xml"), "in-sitemap")

    def test_hindi_page_language(self):
        self.client.post(reverse("set_language"), {"language": "hi", "next": "/"})
        response = self.client.get("/")
        self.assertContains(response, '<html lang="hi"')
        self.assertContains(response, "फ्री ट्रायल शुरू करें")

    def test_progress_photo_only_for_owner_and_own_trainer(self):
        from apps.progress.models import ProgressPhoto

        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder,
            override_settings(PRIVATE_MEDIA_ROOT=folder),
        ):
            member, trainer = make_member(), make_trainer()
            photo = ProgressPhoto(member=member, date=timezone.localdate())
            photo.image.save("front.png", ContentFile(b"image"))
            url = reverse("core:private_media", args=[photo.image.name])
            self.assertEqual(photo.image.url, url)
            self.assertEqual(self.client.get(url).status_code, 302)
            for user in (make_member().user, trainer.user, make_user("ADMIN")):
                self.client.force_login(user)
                self.assertEqual(self.client.get(url).status_code, 404, user.role)
            trainer.client_assignments.create(member=member)
            for user in (member.user, trainer.user):
                self.client.force_login(user)
                response = self.client.get(url)
                self.assertEqual(b"".join(response.streaming_content), b"image")

    def test_private_media_refuses_other_paths(self):
        self.client.force_login(make_user("ADMIN"))
        for path in (
            "../.env",
            "progress/../../.env",
            "unknown/file.png",
            "invoices/x.pdf",
        ):
            response = self.client.get(f"/private-media/{path}")
            self.assertEqual(response.status_code, 404, path)

    def test_back_button_gets_the_full_page(self):
        url, live = reverse("core:branches"), {"HX-Request": "true"}
        partial = self.client.get(url, headers=live)
        self.assertNotContains(partial, "<html")
        self.assertIn("HX-Request", partial["Vary"])
        restored = self.client.get(
            url, headers={**live, "HX-History-Restore-Request": "true"}
        )
        self.assertContains(restored, "<html")
