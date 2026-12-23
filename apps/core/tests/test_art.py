"""Pictures and symbols: the right one for each item, and none that is missing."""

import re
from pathlib import Path

from django.conf import settings
from django.template import Context, Template
from django.test import SimpleTestCase

from apps.blog.models import Article, BlogCategory
from apps.classes.models import ClassType, OnDemandVideo
from apps.community.models import Challenge
from apps.core import art
from apps.core.models import Branch
from apps.core.photo_credits import DRAWINGS, PHOTOS
from apps.core.templatetags import gainz_tags
from apps.nutrition.models import DietType, MealPlan, Recipe
from apps.programs.models import Program
from apps.store.models import Product

STATIC = Path(settings.BASE_DIR) / "static" / "img"


class ArtNameTests(SimpleTestCase):
    def test_words_pick_the_picture(self):
        for item, picture in [
            (Product(name="Steel shaker 700ml"), "shaker"),
            (Product(name="Protein shake"), "shake"),
            (Product(name="Cold coffee with whey"), "coffee"),
            (Program(title="Glute and leg focus", equipment="HOME"), "kettlebell"),
            (Program(title="Six weeks", equipment="DUMBBELLS"), "dumbbells"),
            (ClassType(name="Vinyasa yoga"), "yoga"),
            (ClassType(name="Indoor cycling"), "cycle"),
            (Challenge(title="Move more", challenge_type="STEPS"), "cardio"),
            (Challenge(title="Turn up", challenge_type="ATTENDANCE"), "trophy"),
            (Branch(name="Powai"), "gym"),
        ]:
            with self.subTest(item=str(item)):
                self.assertEqual(art.art_name(item), picture)

    def test_title_counts_before_the_category(self):
        category = BlogCategory(name="Nutrition")
        chai = Article(title="Losing fat without giving up chai", category=category)
        self.assertEqual(art.art_name(chai), "chai")
        plain = Article(title="What to eat today", category=category)
        self.assertEqual(art.art_name(plain), "veg")
        video = OnDemandVideo(
            title="Without equipment", class_type=ClassType(name="HIIT circuit")
        )
        self.assertEqual(art.art_name(video), "rings")

    def test_unknown_product_gets_no_picture(self):
        """A picture of something else would tell the buyer something untrue."""
        self.assertIsNone(art.art_name(Product(name="Gym towel")))
        self.assertEqual(gainz_tags.art_url(Product(name="Gym towel")), "")

    def test_only_egg_dishes_show_eggs(self):
        for diet in DietType.values:
            picture = art.art_name(MealPlan(diet_type=diet))
            self.assertEqual(picture == "nutrition", diet == "EGGETARIAN", diet)
        self.assertEqual(art.art_name(Recipe(title="Masala omelette")), "nutrition")
        self.assertEqual(art.art_name(Recipe(title="Chicken curry")), "curry")
        self.assertEqual(art.art_name(Recipe(title="Pan-grilled paneer")), "veg")

    def test_vegetarian_food_never_shows_meat(self):
        for title in ("Soya chunks in tomato gravy", "Paneer masala", "Veg curry"):
            self.assertEqual(art.art_name(Recipe(title=title)), "veg", title)
        for diet in DietType.values:
            picture = art.art_name(MealPlan(diet_type=diet))
            self.assertEqual(picture == "curry", diet == "NON_VEG", diet)

    def test_branches_do_not_all_look_the_same(self):
        pictures = {art.art_name(Branch(pk=pk)) for pk in range(1, len(art.GYMS) + 1)}
        self.assertEqual(pictures, set(art.GYMS))

    def test_every_photo_names_its_photographer(self):
        files = {path.stem for path in (STATIC / "art").glob("*.webp")}
        self.assertEqual({photo.picture for photo in PHOTOS} | DRAWINGS, files)
        document = Path(settings.BASE_DIR, "docs", "IMAGE_CREDITS.md").read_text(
            "utf-8"
        )
        for photo in PHOTOS:
            self.assertIn(photo.source, document)
            self.assertTrue(photo.title and photo.author, photo.picture)
            self.assertTrue(photo.source.startswith("https://"), photo.picture)
            needs_link = photo.licence.startswith("CC")
            self.assertEqual(bool(photo.licence_url), needs_link, photo.picture)

    def test_every_picture_is_a_file(self):
        names = {name for _, name in art.PICTURES + art.RECIPES}
        names |= set(art.DIETS.values()) | set(art.GYMS) | {"veg"}
        names |= {fallback for _, fallback in art.SOURCES.values() if fallback}
        for template in self.templates():
            names |= set(re.findall(r'(?:\bart=|art_url )"([\w-]+)"', template))
        missing = {n for n in names if not (STATIC / "art" / f"{n}.webp").is_file()}
        self.assertEqual(missing, set())

    def test_every_symbol_is_in_the_sprite(self):
        sprite = set(re.findall(r'id="([\w-]+)"', (STATIC / "icons.svg").read_text()))
        used = set()
        for template in self.templates():
            used |= set(re.findall(r'\{% icon "([\w-]+)"', template))
        self.assertTrue(used)
        self.assertEqual(used - sprite, set())

    @staticmethod
    def templates():
        folder = Path(settings.BASE_DIR) / "templates"
        return [path.read_text(encoding="utf-8") for path in folder.rglob("*.html")]


class ArtTagTests(SimpleTestCase):
    def test_card_art_prefers_the_uploaded_photo(self):
        product = Product(name="Leather lifting belt", image="products/belt.jpg")
        page = Template("{% load gainz_tags %}{% card_art item item.image item.name %}")
        html = page.render(Context({"item": product}))
        self.assertIn("products/belt.jpg", html)
        self.assertIn('alt="Leather lifting belt"', html)
        product.image = ""
        html = page.render(Context({"item": product}))
        self.assertIn("img/art/belt", html)
        self.assertIn('alt=""', html)

    def test_banner_needs_a_picture(self):
        page = Template('{% include "components/page_header.html" with title="Hi" %}')
        self.assertNotIn("has-art", page.render(Context()))
        self.assertIn("has-art", page.render(Context({"art": "gym"})))

    def test_muscle_figure_falls_back_to_the_whole_body(self):
        self.assertIn("muscles/chest", gainz_tags.muscle_url("chest"))
        self.assertIn("muscles/body", gainz_tags.muscle_url("neck"))
        for slug in gainz_tags.MUSCLES | {"body"}:
            self.assertTrue((STATIC / "muscles" / f"{slug}.svg").is_file(), slug)

    def test_tint_is_steady(self):
        self.assertEqual(gainz_tags.tint("Asha Verma"), gainz_tags.tint("Asha Verma"))
        self.assertRegex(gainz_tags.tint("Asha Verma"), r"^var\(--gf-class-\w+\)$")
