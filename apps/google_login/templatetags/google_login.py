from django import template

from apps.google_login.google import is_ready

register = template.Library()


@register.inclusion_tag("google_login/button.html", takes_context=True)
def google_button(context, text="Continue with Google", divider=True):
    """The button, or nothing while the keys of Google are missing in .env."""
    request = context.get("request")
    return {
        "is_ready": is_ready(),
        "text": text,
        "divider": divider,
        "next": request.GET.get("next", "") if request else "",
        "csrf_token": context.get("csrf_token"),
    }
