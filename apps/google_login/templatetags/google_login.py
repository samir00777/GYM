from django import template

from apps.google_login.google import is_ready

register = template.Library()


@register.inclusion_tag("google_login/button.html", takes_context=True)
def google_button(context, text="Continue with Google", divider=True, next=None):
    """The button, or nothing while the keys of Google are missing in .env."""
    request = context.get("request")
    return {
        "is_ready": is_ready(),
        "text": text,
        "divider": divider,
        "next": next or (request.GET.get("next", "") if request else ""),
        "csrf_token": context.get("csrf_token"),
    }


@register.inclusion_tag("google_login/welcome.html", takes_context=True)
def google_welcome(context):
    """A small card for visitors. main.js shows it until they close it."""
    request = context.get("request")
    page = request.resolver_match if request else None
    visitor = bool(page) and not request.user.is_authenticated
    return {
        "is_ready": visitor
        and page.namespace not in ("accounts", "google_login")
        and is_ready(),
        # From the home page a member goes to the dashboard, else back to the same page.
        "next": request.get_full_path() if visitor and request.path != "/" else "",
        "request": request,
        "csrf_token": context.get("csrf_token"),
        "SITE_NAME": context.get("SITE_NAME"),
    }
