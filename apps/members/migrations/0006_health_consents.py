from django.db import migrations


def note_earlier_consents(apps, schema_editor):
    """Members who signed before had to tick the same consent. Now it has a row."""
    HealthDeclaration = apps.get_model("members", "HealthDeclaration")
    ConsentRecord = apps.get_model("core", "ConsentRecord")
    done = set(
        ConsentRecord.objects.filter(purpose="HEALTH").values_list("user", flat=True)
    )
    for declaration in HealthDeclaration.objects.select_related("member").order_by(
        "-signed_at"
    ):
        user_id = declaration.member.user_id
        if user_id in done or not declaration.answers.get("consent_to_store"):
            continue
        ConsentRecord.objects.create(
            user_id=user_id,
            purpose="HEALTH",
            given_at=declaration.signed_at,
            ip_address=declaration.ip_address,
            source="health declaration",
        )
        done.add(user_id)


class Migration(migrations.Migration):
    dependencies = [
        ("members", "0005_parents_and_paper"),
        ("core", "0006_legal_drafts"),
    ]
    operations = [
        migrations.RunPython(note_earlier_consents, migrations.RunPython.noop)
    ]
