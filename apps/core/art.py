"""Which picture a card shows while nobody has uploaded a photo for it.

The pictures are drawn for this site and live in static/img/art. A picture must never
claim something untrue: a vegetarian plan does not get the bowl with eggs, and a product
nobody drew a picture for gets none.
"""

import re

# The first pattern that is found decides, so the specific ones come first.
PICTURES = [
    (re.compile(pattern), name)
    for pattern, name in [
        (r"shaker|bottle", "shaker"),
        (r"\bstraps?\b|\bwraps?\b", "straps"),
        (r"\bbelt\b", "belt"),
        (r"\bbands?\b", "bands"),
        (r"\btee\b|t-shirt", "tee"),
        (r"creatine", "creatine"),
        (r"coffee|\bchai\b", "coffee"),
        (r"\bshakes?\b|smoothie|lassi", "shake"),
        (r"\bwhey\b", "whey"),
        (r"boxing", "boxing"),
        (r"\byoga\b|\bmat\b", "yoga"),
        (r"\bdance\b|zumba", "dance"),
        (r"cycling|\bspin\b|\bbike\b", "cycle"),
        (r"sauna|steam|ice bath", "sauna"),
        (r"stretch|recover|sleep|mobility|\bdesk\b|posture|foam roll", "recovery"),
        (r"hiit|circuit|fat.loss|weight.loss", "hiit"),
        (r"pull-?up|bodyweight|without equipment", "rings"),
        (r"skipping|\bsteps\b|running|cardio", "cardio"),
        (r"kettlebell|glute|\blegs?\b", "kettlebell"),
        (r"barbell|strength|volume|one-rep", "strength"),
        (r"full gym|hypertrophy", "gym"),
        (r"dumbbell|muscle", "dumbbells"),
        (r"nutrition|protein|recipe|\bfood\b", "veg"),
    ]
]
RECIPES = [
    (re.compile(pattern), name)
    for pattern, name in [
        (r"\beggs?\b|omelette|bhurji", "nutrition"),
        (r"\boats\b|porridge|muesli|banana", "oats"),
        (r"\bdal\b|khichdi|chilla|sambar|lentil", "dal"),
        (r"gravy|curry|masala|chicken|mutton|\bfish\b|prawn|soya", "curry"),
    ]
]
DIETS = {"EGGETARIAN": "nutrition", "NON_VEG": "curry", "VEGAN": "dal"}

# Which fields to look at, in this order, and the picture when none of them matches.
SOURCES = {
    "article": (("title", "category"), "strength"),
    "branch": ((), "gym"),
    "challenge": (("title", "challenge_type"), "trophy"),
    "classtype": (("name",), "gym"),
    "ondemandvideo": (("title", "class_type"), "hiit"),
    "product": (("name",), None),
    "recipe": (("title",), "veg"),
    "program": (("title", "get_equipment_display", "get_goal_display"), "strength"),
}


def words_of(item, field) -> str:
    value = getattr(item, field)
    return str(value() if callable(value) else value or "").lower()


def art_name(item) -> str | None:
    """Name of the picture for a model instance. A name given as text is kept."""
    if not item or isinstance(item, str):
        return item or None
    kind = item._meta.model_name
    if kind == "mealplan":
        return DIETS.get(item.diet_type, "veg")
    fields, fallback = SOURCES[kind]
    # The title says more than the category, so every field gets its own turn.
    for field in fields:
        words = words_of(item, field)
        for rule, name in RECIPES if kind == "recipe" else PICTURES:
            if rule.search(words):
                return name
    return fallback
