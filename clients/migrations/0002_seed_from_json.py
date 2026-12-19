import json
from pathlib import Path

from django.db import migrations

DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "clients.json"


def seed(apps, schema_editor):
    ClientState = apps.get_model("clients", "ClientState")
    ClientAlias = apps.get_model("clients", "ClientAlias")
    if ClientState.objects.exists():
        return
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    import re
    for roster in ("main", "rs"):
        ClientState.objects.bulk_create([
            ClientState(roster=roster, state=code, client=client,
                        key=re.sub(r"[^a-z0-9]", "", client.casefold()))
            for code, client in data[roster]
        ])
    ClientAlias.objects.bulk_create([
        ClientAlias(client=client, alias=alias)
        for client, aliases in data["aliases"].items() for alias in aliases
    ])


class Migration(migrations.Migration):
    dependencies = [("clients", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
