"""Search parameters, filtering, sorting and row building, shared by the page and exports."""
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.db.models import F, Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Length

from portals.models import MappingOption, Portal, Status
from sheets.models import Job
from sheets.parser import format_rate
from .models import FIELD_KEYS, FIELD_LABELS, DisplaySetting
from .states import spellings, split_states

TEXT_FILTERS = ["job_title", "specialty", "degree", "city", "state"]
SESSION_KEY = "search_fields"
KNOWN_KEY = "search_fields_known"
BLANK = "-"


@dataclass
class Params:
    text: dict = field(default_factory=dict)
    job_id_raw: str = ""
    job_ids: list = field(default_factory=list)
    rate_min: Decimal = None
    rate_max: Decimal = None
    rate_min_raw: str = ""
    rate_max_raw: str = ""
    statuses: list = field(default_factory=list)
    portals: list = field(default_factory=list)
    fields: list = field(default_factory=list)
    extra: bool = False
    sort: str = "portal"
    dir: str = "asc"
    errors: list = field(default_factory=list)
    labels: dict = field(default_factory=dict)


def field_labels():
    """{key: label} of every result column: the standard ones, then admin-added options."""
    options = dict(MappingOption.objects.values_list("key", "label"))
    labels = {"portal": FIELD_LABELS["portal"]}
    for key in FIELD_KEYS:  # built-ins keep their usual order; a deleted one disappears
        if key in options:
            labels[key] = options[key]
    for key, label in MappingOption.objects.filter(is_builtin=False).values_list("key", "label"):
        labels[key] = label
    return labels


def default_fields(labels=None):
    labels = labels or field_labels()
    row = DisplaySetting.objects.first()
    keys = set(row.default_fields) if row else set()
    return [k for k in labels if k in keys] or list(labels)


def _clean_fields(values, labels):
    chosen = set(values)
    return [k for k in labels if k in chosen]


def _parse_rate(raw, label, errors):
    raw = (raw or "").strip()
    if not raw:
        return None, ""
    try:
        value = Decimal(raw.lstrip("$").replace(",", ""))
        if value < 0 or not value.is_finite():
            raise InvalidOperation
        return value, raw
    except InvalidOperation:
        errors.append(f"{label} must be a number; that filter was ignored.")
        return None, ""


def parse_params(request):
    g = request.GET
    p = Params()
    p.labels = labels = field_labels()
    # A filter for a column the admin deleted is ignored.
    p.text = {f: g.get(f, "").strip() if f in labels else "" for f in TEXT_FILTERS}
    # State takes several values (comma-separated, or the field repeated).
    p.text["state"] = ", ".join(split_states(",".join(g.getlist("state")))) if "state" in labels else ""

    p.job_id_raw = g.get("job_id", "").strip()
    p.job_ids = [x for x in re.split(r"[\s,;]+", p.job_id_raw) if x]

    p.rate_min, p.rate_min_raw = _parse_rate(g.get("rate_min"), "Min bill rate", p.errors)
    p.rate_max, p.rate_max_raw = _parse_rate(g.get("rate_max"), "Max bill rate", p.errors)

    if "bill_rate" not in labels:
        p.rate_min = p.rate_max = None
        p.rate_min_raw = p.rate_max_raw = ""
    p.statuses = [s.strip() for s in g.getlist("status") if s.strip()] if "status" in labels else []
    p.portals = [int(x) for x in g.getlist("portal") if x.isdigit()]

    chosen = _clean_fields(g.getlist("fields"), labels)
    if chosen:
        request.session[SESSION_KEY] = chosen
        request.session[KNOWN_KEY] = list(labels)
        p.fields = chosen
    else:
        remembered = _clean_fields(request.session.get(SESSION_KEY, []), labels)
        if remembered:
            # Columns added since the user last chose still show up if they are defaults.
            known = request.session.get(KNOWN_KEY) or FIELD_KEYS
            new = [k for k in default_fields(labels) if k not in known]
            p.fields = _clean_fields(remembered + new, labels)
        else:
            p.fields = default_fields(labels)

    p.extra = g.get("extra") == "1"
    sort = g.get("sort", "portal")
    p.sort = sort if sort in labels else "portal"
    p.dir = "desc" if g.get("dir") == "desc" else "asc"
    return p


def apply_filters(p):
    qs = Job.objects.filter(portal__is_active=True)
    for f in TEXT_FILTERS:
        if not p.text[f]:
            continue
        if f == "state":
            # Any of the listed states. CO, Colorado or "CO - Colorado" all find both ways of
            # writing a state; text that is not a state still matches as a fragment.
            match = Q()
            for entry in split_states(p.text[f]):
                both = spellings(entry)
                if both:
                    match |= Q(state__iexact=both[0]) | Q(state__iexact=both[1])
                else:
                    match |= Q(state__icontains=entry)
            qs = qs.filter(match)
        else:
            qs = qs.filter(**{f"{f}__icontains": p.text[f]})
    if p.job_ids:
        qs = qs.filter(job_id__in=p.job_ids)  # exact match, one or several IDs
    if p.rate_min is not None:
        qs = qs.filter(bill_rate__gte=p.rate_min)
    if p.rate_max is not None:
        qs = qs.filter(bill_rate__lte=p.rate_max)
    if p.statuses:
        q = Q()
        for s in p.statuses:
            q |= Q(status__iexact=s)
        qs = qs.filter(q)
    if p.portals:
        qs = qs.filter(portal_id__in=p.portals)
    return qs


def apply_order(qs, p):
    desc = p.dir == "desc"

    def direction(expr, nulls_last=False):
        if desc:
            return expr.desc(nulls_last=True) if nulls_last else expr.desc()
        return expr.asc(nulls_last=True) if nulls_last else expr.asc()

    if p.sort == "portal":
        primary = [direction(F("portal__name"))]
    elif p.sort == "job_id":
        # Job IDs are text; sort shorter (smaller) numbers first so 9 < 10 < 100.
        primary = [direction(Length("job_id")), direction(F("job_id"))]
    elif p.sort == "bill_rate":
        primary = [direction(F("bill_rate"), nulls_last=True)]
    elif p.sort in FIELD_LABELS:
        primary = [direction(F(p.sort))]
    else:
        primary = [direction(KeyTextTransform(p.sort, "custom"), nulls_last=True)]
    tiebreak = [F("portal__name").asc(), Length("job_id").asc(), F("job_id").asc(), "pk"]
    return qs.order_by(*primary, *tiebreak)


def extra_headers(qs):
    """Unmapped column names present in the filtered jobs, alphabetical."""
    names = set()
    for extra in qs.order_by().values_list("extra", flat=True).iterator(chunk_size=2000):
        if extra:
            names.update(extra.keys())
    return sorted(names, key=str.casefold)


def display_cells(job, fields, extras):
    cells = []
    for f in fields:
        if f == "portal":
            cells.append(job.portal.name)
        elif f == "bill_rate":
            cells.append(format_rate(job.bill_rate))
        elif f in FIELD_LABELS:
            cells.append(getattr(job, f))
        else:
            cells.append((job.custom or {}).get(f, BLANK))
    extra = job.extra or {}
    cells.extend(extra.get(name, BLANK) for name in extras)
    return cells


def build_qs(p, **overrides):
    """Querystring that reproduces the current search (used by sort, page and export links)."""
    pairs = [(f, v) for f, v in p.text.items() if v]
    if p.job_id_raw:
        pairs.append(("job_id", p.job_id_raw))
    if p.rate_min_raw:
        pairs.append(("rate_min", p.rate_min_raw))
    if p.rate_max_raw:
        pairs.append(("rate_max", p.rate_max_raw))
    pairs += [("status", s) for s in p.statuses]
    pairs += [("portal", str(x)) for x in p.portals]
    pairs += [("fields", k) for k in p.fields]
    if p.extra:
        pairs.append(("extra", "1"))
    pairs.append(("sort", overrides.get("sort", p.sort)))
    pairs.append(("dir", overrides.get("dir", p.dir)))
    return urlencode(pairs)


def status_options():
    """Admin's status list first, then any other values present in the data."""
    listed = list(Status.objects.values_list("value", flat=True))
    lowered = {s.casefold() for s in listed}
    present = (
        Job.objects.filter(portal__is_active=True).order_by().values_list("status", flat=True).distinct()
    )
    extra = sorted({s for s in present if s.casefold() not in lowered}, key=str.casefold)
    return listed + extra


def active_portals():
    return list(Portal.objects.filter(is_active=True).values("id", "name"))
