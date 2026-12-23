from django.core.management import call_command
from django.db import migrations


def make_table(apps, schema_editor):
    """The table for the shared cache. Does nothing when it is there or with Redis."""
    call_command(
        "createcachetable", database=schema_editor.connection.alias, verbosity=0
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]

    operations = [migrations.RunPython(make_table, migrations.RunPython.noop)]
