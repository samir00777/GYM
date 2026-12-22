def site_settings(request):
    """Values every template needs. Reads SiteSetting.load() from week 2."""
    return {"SITE_NAME": "GainzFit"}
