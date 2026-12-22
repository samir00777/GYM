from django import template

from apps.core.utils import format_inr, whatsapp_link

register = template.Library()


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
