from django.db import migrations

BUILTIN = [("job_id", "Job ID"), ("degree", "Degree"), ("job_title", "Job title"),
           ("specialty", "Specialty"), ("city", "City"), ("state", "State"),
           ("bill_rate", "Bill rate"), ("status", "Status")]


def seed(apps, schema_editor):
    MappingOption = apps.get_model("portals", "MappingOption")
    PortalMapping = apps.get_model("portals", "PortalMapping")
    for position, (key, label) in enumerate(BUILTIN, start=1):
        MappingOption.objects.get_or_create(
            key=key, defaults={"label": label, "position": position, "is_builtin": True}
        )
        # Existing portal mappings take the listed order.
        PortalMapping.objects.filter(standard_field=key).update(position=position)


class Migration(migrations.Migration):
    dependencies = [("portals", "0003_mapping_options")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
