"""Replace the Clients lists in the database with the contents of the Clients workbook.

Careful: this overwrites everything, including changes made under Clients > Manage.

    python manage.py import_clients "Clients 1.xlsx"

Main list = "Gautam" sheet + "All Portals" sheet, merged. RightSourcing list = "RS Clients" sheet.
State names are normalised to the two-letter code; client spellings that differ between the two
sheets are mapped to one name (see ALL_PORTALS_NAMES). Duplicates are dropped.
"""
import re

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook

from clients.models import ClientAlias, ClientState
from jobsearch.states import BY_ABBR, BY_NAME

# "All Portals" heading -> the name the Gautam sheet uses for the same client.
ALL_PORTALS_NAMES = {
    "AHSA": "Trio_AHSA",
    "B4Health - GHR": "B4Health_GHR",
    "B4Health - Simplifi": "B4Health_Simpli Fi",
    "Blue Sky Suplimental health": "Bluesky_Supplemental Health",
    "TRS - Centrafi": "Centrafi_TRS",
    "FavirateStaffing": "FavouriteStaffing_FMS",
    "Flintis": "FlentisPro_Ochsner_Talentprocure",
    "Intellify": "Intellify_Cross country",
    "Liquid Compass": "Liquid_Compass",
    "Medifis": "Medefis",
    "Medical Solution": "Medical_Solution",
    "Swiftwise": "ShiftWise",
    "Vendly - Midwest": "Vandly_Advocate_Midwest",
    "Vendly - Southest": "Vandly_Advocate_SouthEast",
    "Vendly Corewell": "Vandly_CoreWell",
    "Vendly_ST_Fancisco_ Health": "Vandly_st_francis",
    "WestWay": "Westway",
    "AYA": "Aya",
}
STATE_ALIASES = {"washington dc": "DC", "dc": "DC", "d.c.": "DC"}


def pretty(name):
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip()


def state_code(text):
    """Two-letter code for "Colorado", "CO - Colorado", "PA- Pennsyvania", "Washington DC"."""
    text = " ".join(str(text).split())
    low = text.casefold()
    if low in STATE_ALIASES:
        return STATE_ALIASES[low]
    if low in BY_NAME:
        return BY_NAME[low]
    m = re.match(r"([A-Za-z]{2})\s*-\s*", text)  # the code leads; the spelling after it may be wrong
    if m and m.group(1).upper() in BY_ABBR:
        return m.group(1).upper()
    if text.upper() in BY_ABBR:
        return text.upper()
    return None


def sheet(wb, name):
    for ws in wb.worksheets:
        if ws.title.strip().casefold() == name.casefold():
            return ws
    raise CommandError(f'Sheet "{name}" not found. Sheets: {[w.title for w in wb.worksheets]}')


def read_gautam(ws, problems):
    pairs = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or not row[0]:
            continue
        code = state_code(row[0])
        if not code:
            problems.append(f"Gautam: unknown state {row[0]!r}")
            continue
        for cell in row[1:]:
            for part in str(cell or "").split(","):  # a cell may hold two clients
                if part.strip():
                    pairs.append((code, pretty(part)))
    return pairs


def read_all_portals(ws, problems):
    pairs = []
    for col in ws.iter_cols(values_only=True):
        cells = [c for c in col if c is not None and str(c).strip()]
        if not cells:
            continue
        head = str(cells[0]).strip()
        client = pretty(ALL_PORTALS_NAMES.get(head, head))
        for cell in cells[1:]:
            code = state_code(cell)
            if code:
                pairs.append((code, client))
            else:
                problems.append(f"All Portals ({head}): unknown state {cell!r}")
    return pairs


def read_rs(ws, problems):
    pairs, current = [], []
    for row in ws.iter_rows(min_row=2, values_only=True):
        state, client = (row + (None, None))[:2]
        if state and str(state).strip():
            # "Virginia, CA" lists two states; a blank state continues the one above.
            current = []
            for part in str(state).split(","):
                code = state_code(part)
                if code:
                    current.append(code)
                else:
                    problems.append(f"RS Clients: unknown state {part.strip()!r}")
        if client and str(client).strip():
            if not current:
                problems.append(f"RS Clients: {client!r} has no state")
            for code in current:
                pairs.append((code, " ".join(str(client).split())))
    return pairs


def unique(pairs):
    seen, out = set(), []
    for code, client in pairs:
        key = (code, re.sub(r"[^a-z0-9]", "", client.casefold()))
        if key not in seen:
            seen.add(key)
            out.append([code, client])
    return sorted(out, key=lambda p: (p[0], p[1].casefold()))


class Command(BaseCommand):
    help = "Replace the Clients lists in the database with the Clients workbook."

    def add_arguments(self, parser):
        parser.add_argument("workbook")

    def handle(self, *args, workbook, **opts):
        wb = load_workbook(workbook, data_only=True)
        problems = []
        gautam = read_gautam(sheet(wb, "Gautam"), problems)
        portals = read_all_portals(sheet(wb, "All Portals"), problems)
        rs = read_rs(sheet(wb, "RS Clients"), problems)
        main = unique(gautam + portals)
        rs = unique(rs)

        aliases = {}
        for old, new in ALL_PORTALS_NAMES.items():
            if pretty(old).casefold() != pretty(new).casefold():
                aliases.setdefault(pretty(new), []).append(pretty(old))
        with transaction.atomic():
            ClientState.objects.all().delete()
            ClientAlias.objects.all().delete()
            ClientState.objects.bulk_create(
                [ClientState(roster=r, state=c, client=n, key=re.sub(r"[^a-z0-9]", "", n.casefold()))
                 for r, pairs in (("main", main), ("rs", rs)) for c, n in pairs])
            ClientAlias.objects.bulk_create(
                [ClientAlias(client=c, alias=a) for c, al in aliases.items() for a in al])
        self.stdout.write(f"Main: {len(gautam)} + {len(portals)} rows -> {len(main)} unique pairs, "
                          f"{len({c for _, c in main})} clients, {len({s for s, _ in main})} states.")
        self.stdout.write(f"RightSourcing: {len(rs)} pairs.")
        for p in problems:
            self.stderr.write(f"WARNING {p}")
