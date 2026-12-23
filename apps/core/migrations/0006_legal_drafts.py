from django.db import migrations


def load(apps, schema_editor):
    from apps.core.legal import load_drafts

    load_drafts(apps.get_model("core", "LegalDocument"))


class Migration(migrations.Migration):
    dependencies = [("core", "0005_legal")]
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
