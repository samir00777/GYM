"""Which picture a card shows while nobody has uploaded a photo for it.

The pictures live in static/img/art: free photos, listed in photo_credits.py, and a few
drawings of shop goods. A picture must never claim something untrue: a vegetarian dish
does not get the chicken curry or the eggs, and a product without a picture gets none.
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
        (r"coffee", "coffee"),
        (r"\bchai\b", "chai"),
        (r"\bshakes?\b|smoothie|lassi", "shake"),
        (r"\bwhey\b", "whey"),
        (r"boxing", "boxing"),
        (r"\byoga\b|\bmat\b", "yoga"),
        (r"\bdance\b|zumba", "dance"),
        (r"cycling|\bspin\b|\bbike\b", "cycle"),
        (r"sauna|steam|ice bath", "sauna"),
        (r"\bdesk\b|posture|sleep", "stretch"),
        (r"stretch|recover|mobility|foam roll", "recovery"),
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
        (r"chicken|mutton|\blamb\b|\bfish\b|prawn", "curry"),
    ]
]
# A thali can hold onion, garlic or potato, so the Jain plan shows fruit and oats.
DIETS = {
    "EGGETARIAN": "nutrition",
    "NON_VEG": "curry",
    "VEGAN": "dal",
    "JAIN": "oats",
}

# A room gets a photo of such a room, or none. The symbol stands in where none fits.
FACILITIES = [
    (re.compile(pattern), name)
    for pattern, name in [
        (r"boxing", "boxing"),
        (r"cycling|\bspin\b", "cycle"),
        (r"dance", "dance"),
        (r"yoga", "yoga"),
        (r"sauna", "sauna"),
        (r"\bcaf[eé]", "coffee"),
        (r"cardio|treadmill", "gym-treadmills"),
        (r"cross-?training|functional", "gym-balls"),
        (r"strength|weights", "gym-dumbbells"),
    ]
]
FACILITY_SYMBOLS = [
    (re.compile(pattern), name)
    for pattern, name in [
        (r"steam|ice|pool|shower room", "water"),
        (r"locker", "lock"),
        (r"massage|physio", "heart"),
        (r"parking", "pin"),
    ]
]

# Branches without a photo of their own do not all look the same.
GYMS = (
    "gym",
    "gym-dumbbells",
    "gym-barbell",
    "gym-racks",
    "gym-treadmills",
    "gym-balls",
)

# Which fields to look at, in this order, and the picture when none of them matches.
SOURCES = {
    "article": (("title", "category"), "strength"),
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


def facility_symbol(name: str) -> str:
    """Name of the symbol in icons.svg for a facility without a fitting photo."""
    for rule, symbol in FACILITY_SYMBOLS:
        if rule.search(name.lower()):
            return symbol
    return "dumbbell"


def art_name(item) -> str | None:
    """Name of the picture for a model instance. A name given as text is kept."""
    if not item or isinstance(item, str):
        return item or None
    kind = item._meta.model_name
    if kind == "mealplan":
        return DIETS.get(item.diet_type, "veg")
    if kind == "amenity":
        words = item.name.lower()
        return next((name for rule, name in FACILITIES if rule.search(words)), None)
    if kind == "branch":
        return GYMS[(item.pk or 0) % len(GYMS)]
    fields, fallback = SOURCES[kind]
    # The title says more than the category, so every field gets its own turn.
    for field in fields:
        words = words_of(item, field)
        for rule, name in RECIPES if kind == "recipe" else PICTURES:
            if rule.search(words):
                return name
    return fallback
