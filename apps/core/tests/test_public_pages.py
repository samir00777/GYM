"""The public website: gym information, coaching, and the way to each form."""

import re

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.core import art
from apps.core.models import Amenity, Branch
from apps.core.testing import make_branch, make_trainer, make_user
from apps.enquiries.models import Enquiry
from apps.training.models import PTPackage

PAGES = ["home", "about", "facilities", "coaching", "contact"]
WEEK = {str(day): ["05:00", "23:00"] for day in range(7)}


def make_package(**fields):
    values = {"title": "8 sessions", "sessions_count": 8, "price": 8800, **fields}
    return PTPackage.objects.create(**values)


class HoursTests(SimpleTestCase):
    def lines(self, **fields):
        summary = Branch(**fields).hours_summary()
        return [f"{line['days']}: {line['hours']}" for line in summary]

    def test_same_hours_share_a_line(self):
        self.assertEqual(self.lines(is_24x7=True), ["Every day: open 24 hours"])
        self.assertEqual(self.lines(opening_hours=WEEK), ["Every day: 05:00 to 23:00"])
        mixed = {**WEEK, "5": ["07:00", "20:00"], "6": None}
        self.assertEqual(
            self.lines(opening_hours=mixed),
            [
                "Monday to Friday: 05:00 to 23:00",
                "Saturday: 07:00 to 20:00",
                "Sunday: Closed",
            ],
        )

    def test_unknown_hours_are_not_called_closed(self):
        self.assertEqual(self.lines(), [])


class FacilityTests(TestCase):
    url = "/facilities/"

    def setUp(self):
        self.branch = make_branch(name="Powai")
        self.sauna = Amenity.objects.create(
            name="Sauna", description="Dry heat after training.", is_published=True
        )
        self.branch.amenities.add(self.sauna)

    def test_page_shows_the_facility_and_its_branch(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Dry heat after training.")
        self.assertContains(page, self.branch.get_absolute_url())
        self.assertContains(page, "These are example photos")
        self.assertContains(page, "Every day, open 24 hours")

    def test_only_approved_facilities_are_public(self):
        draft = Amenity.objects.create(name="Secret pool")
        self.assertFalse(draft.is_published)
        self.branch.amenities.add(draft)
        for url in (self.url, reverse("core:branches"), self.branch.get_absolute_url()):
            page = self.client.get(url)
            self.assertContains(page, "Sauna")
            self.assertNotContains(page, "Secret pool")

    def test_facility_without_a_branch_is_left_out(self):
        Amenity.objects.create(name="Climbing wall", is_published=True)
        self.assertNotContains(self.client.get(self.url), "Climbing wall")

    def test_no_facilities_yet(self):
        Amenity.objects.all().delete()
        self.assertContains(self.client.get(self.url), "No facilities are listed yet")

    def test_pictures_only_where_they_are_true(self):
        for name, picture in [
            ("Sauna", "sauna"),
            ("Café", "coffee"),
            ("Cross-training rig", "gym-balls"),
            ("Lockers and showers", None),
            ("Massage chair", None),
        ]:
            self.assertEqual(art.art_name(Amenity(name=name)), picture, name)
        self.assertEqual(art.facility_symbol("Lockers and showers"), "lock")
        self.assertEqual(art.facility_symbol("Something new"), "dumbbell")


class CoachingTests(TestCase):
    url = "/coaching/"

    def test_only_services_on_sale_are_shown(self):
        make_package()
        make_package(title="Old online", mode="ONLINE", is_active=False)
        page = self.client.get(self.url)
        self.assertContains(page, "See personal training")
        self.assertNotContains(page, "Online coaching")
        self.assertNotContains(page, "Nutrition coaching")

    def test_cheapest_package_gives_the_price(self):
        cheap = make_package(title="Single session", price=1200)
        make_package()
        self.assertEqual(self.client.get(self.url).context["in_person"], cheap)

    def test_trainers_who_left_are_not_shown(self):
        here, gone = make_trainer(), make_trainer()
        gone.user.is_active = False
        gone.user.save()
        shown = list(self.client.get(self.url).context["trainers"])
        self.assertEqual(shown, [here])

    def test_nothing_on_sale(self):
        self.assertContains(self.client.get(self.url), "No coaching packages are on")


class WayToTheFormsTests(TestCase):
    def test_every_page_leads_to_enquiry_tour_and_training(self):
        urls = [reverse(f"core:{name}") for name in PAGES] + [reverse("programs:list")]
        for url in urls:
            page = self.client.get(url)
            self.assertContains(page, reverse("enquiries:create") + "?interest=")
            self.assertContains(page, reverse("tours:list"))
            self.assertContains(page, reverse("training:packages"))

    def test_trainers_get_no_link_to_a_form_they_may_not_send(self):
        self.client.force_login(make_user("TRAINER"))
        page = self.client.get(reverse("core:facilities"))
        self.assertNotContains(page, "?interest=MEMBERSHIP")

    def test_pages_open_for_every_role(self):
        for role in ("MEMBER", "TRAINER", "FRONT_DESK", "MANAGER", "ADMIN"):
            self.client.force_login(make_user(role))
            for name in PAGES:
                page = self.client.get(reverse(f"core:{name}"))
                self.assertEqual(page.status_code, 200, f"{role} {name}")

    def test_empty_enquiry_is_refused_with_a_reason(self):
        page = self.client.post(reverse("enquiries:create"), {})
        self.assertEqual(page.status_code, 200)
        for field in ("name", "phone"):
            self.assertIn(field, page.context["form"].errors)
        self.assertFalse(Enquiry.objects.exists())

    def test_no_broken_link_on_the_public_pages(self):
        """Opens every internal link that a visitor finds on the main pages."""
        make_trainer(branch=make_branch(name="Powai"))
        make_package()
        found = {}
        for name in PAGES:
            url = reverse(f"core:{name}")
            html = self.client.get(url).content.decode()
            for link in re.findall(r'<a [^>]*href="(/[^"#]*)', html):
                found.setdefault(link.replace("&amp;", "&"), url)
        self.assertGreater(len(found), 25)
        broken = {
            link: page
            for link, page in found.items()
            if self.client.get(link).status_code >= 400
        }
        self.assertEqual(broken, {})
