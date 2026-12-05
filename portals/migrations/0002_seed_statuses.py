from django.db import migrations

INITIAL = ["Open", "Filled", "On Hold", "Closed", "Pending"]


def seed(apps, schema_editor):
    Status = apps.get_model("portals", "Status")
    for i, value in enumerate(INITIAL, start=1):
        Status.objects.get_or_create(value=value, defaults={"sort_order": i})


class Migration(migrations.Migration):
    dependencies = [("portals", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
