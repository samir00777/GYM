from zlib import crc32

from django import template
from django.templatetags.static import static
from django.utils.html import format_html

from apps.core.art import art_name
from apps.core.utils import format_inr, whatsapp_link

register = template.Library()

TINTS = ("strength", "cardio", "yoga", "recovery", "dance", "boxing")
MUSCLES = {
    "biceps", "calves", "chest", "core", "forearms", "glutes", "hamstrings", "lats",
    "lower-back", "quads", "shoulders", "triceps", "upper-back",
}  # fmt: skip


@register.simple_tag
def art_url(item):
    """Address of the stand-in picture for an item, or "" when there is none."""
    name = art_name(item)
    return static(f"img/art/{name}.webp") if name else ""


@register.inclusion_tag("components/card_art.html")
def card_art(item, photo=None, alt=""):
    """The uploaded photo of an item, or else the stand-in picture that fits it."""
    return {"url": photo.url if photo else art_url(item), "alt": alt if photo else ""}


@register.simple_tag
def muscle_url(slug):
    """Small body figure with one muscle lit up."""
    return static(f"img/muscles/{slug if slug in MUSCLES else 'body'}.svg")


@register.simple_tag
def icon(name):
    """One symbol from static/img/icons.svg. It is decoration: put the words next to it."""
    return format_html(
        '<svg class="gf-i" aria-hidden="true"><use href="{}#{}"/></svg>',
        static("img/icons.svg"),
        name,
    )


@register.filter
def tint(name):
    """A colour that stays the same for one name, for pictures made of initials."""
    return f"var(--gf-class-{TINTS[crc32(str(name).encode()) % len(TINTS)]})"


@register.filter
def inr(value):
    return format_inr(value)


@register.filter
def initials(name):
    return "".join(word[0] for word in str(name).split()[:2]).upper()


@register.simple_tag(takes_context=True)
def active_link(context, *view_names):
    """'active' when the current page is one of view_names ('app:page' or 'app')."""
    match = getattr(context.get("request"), "resolver_match", None)
    if match and (match.view_name in view_names or match.namespace in view_names):
        return "active"
    return ""


@register.simple_tag(takes_context=True)
def query_string(context, **changes):
    """Current query string with changes applied; None removes a key."""
    params = context["request"].GET.copy()
    for key, value in changes.items():
        if value is None:
            params.pop(key, None)
        else:
            params[key] = value
    return f"?{params.urlencode()}" if params else "?"


@register.filter
def get_item(mapping, key):
    return mapping.get(key)


@register.filter
def times(number):
    """range(number), for repeating markup."""
    return range(int(number or 0))


register.filter("whatsapp", whatsapp_link)
