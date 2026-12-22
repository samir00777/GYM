from .models import SiteSetting


def site_settings(request):
    """Gym details for every template."""
    site = SiteSetting.load()
    return {"SITE_NAME": site.gym_name, "site": site}
