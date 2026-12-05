from django.db import migrations

ALL_FIELDS = ["portal", "job_id", "job_title", "degree", "specialty",
              "city", "state", "bill_rate", "status"]


def seed(apps, schema_editor):
    DisplaySetting = apps.get_model("jobsearch", "DisplaySetting")
    if not DisplaySetting.objects.exists():
        DisplaySetting.objects.create(default_fields=ALL_FIELDS)


class Migration(migrations.Migration):
    dependencies = [("jobsearch", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
