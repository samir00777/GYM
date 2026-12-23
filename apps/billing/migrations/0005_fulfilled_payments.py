from django.db import migrations
from django.db.models import F


def remember_delivery(apps, schema_editor):
    """Until now the invoice was the sign that a payment had been delivered."""
    Payment = apps.get_model("billing", "Payment")
    Payment.objects.filter(invoice__isnull=False, fulfilled_at=None).update(
        fulfilled_at=F("paid_at")
    )


class Migration(migrations.Migration):
    dependencies = [("billing", "0004_webhooks")]

    operations = [migrations.RunPython(remember_delivery, migrations.RunPython.noop)]
