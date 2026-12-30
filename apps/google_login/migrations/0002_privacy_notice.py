"""Says in the privacy notice what Google learns and tells. The old version is kept."""

from django.db import migrations
from django.utils import timezone

BEFORE = "- **Google Fonts** gives"
LINE = (
    "- **Google** tells us your name, email address and account number when you log in "
    "with Google. We never see your Google password, and Google learns that you use this "
    "website.\n"
)


def add_line(apps, schema_editor):
    documents = apps.get_model("core", "LegalDocument").objects
    old = documents.filter(kind="privacy", language="en", is_current=True).first()
    # A text that a lawyer has checked, or that already says it, stays as it is.
    if not old or old.is_checked or LINE in old.body or BEFORE not in old.body:
        return
    newest = documents.filter(kind="privacy", language="en").order_by("-version").first()
    documents.filter(pk=old.pk).update(is_current=False)
    documents.create(
        kind="privacy",
        language="en",
        version=newest.version + 1,
        title=old.title,
        body=old.body.replace(BEFORE, LINE + BEFORE, 1),
        effective_from=timezone.localdate(),
        is_current=True,
    )


class Migration(migrations.Migration):
    dependencies = [("google_login", "0001_initial"), ("core", "0008_stored_files")]

    operations = [migrations.RunPython(add_line, migrations.RunPython.noop)]
