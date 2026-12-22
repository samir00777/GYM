from django import template

from apps.community.services import public_name as name_of

register = template.Library()


@register.filter
def public_name(user):
    """First name and last initial, the only form of a name other members see."""
    return name_of(user)
