from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def picon(name, size=24, css=""):
    """One symbol of static/custom_admin/icons.svg. The words stand next to it."""
    return format_html(
        '<svg class="shrink-0 {}" width="{}" height="{}" fill="currentColor" '
        'aria-hidden="true"><use href="{}#{}"/></svg>',
        css,
        size,
        size,
        static("custom_admin/icons.svg"),
        name,
    )
