import csv
import io
from dataclasses import replace

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell

from jobsheets.ui import status_pill
from . import queries as q
from .states import STATES, split_states

PAGE_SIZE = 50


def _filtered(request):
    p = q.parse_params(request)
    qs = q.apply_order(q.apply_filters(p), p).select_related("portal")
    return p, qs


def _chips(p, portals):
    """One removable chip per active filter; its link is the same search without that filter."""
    found = []
    if p.job_id_raw:
        found.append((f"Job ID: {p.job_id_raw}", replace(p, job_id_raw="")))
    for state in split_states(p.text.get("state", "")):  # one removable chip per state
        rest = [x for x in split_states(p.text["state"]) if x != state]
        found.append((f"{p.labels['state']}: {state}", replace(p, text={**p.text, "state": ", ".join(rest)})))
    for key, value in p.text.items():
        if value and key != "state":
            found.append((f"{p.labels[key]}: {value}", replace(p, text={**p.text, key: ""})))
    if p.rate_min_raw:
        found.append((f"Min rate: {p.rate_min_raw}", replace(p, rate_min_raw="")))
    if p.rate_max_raw:
        found.append((f"Max rate: {p.rate_max_raw}", replace(p, rate_max_raw="")))
    for status in p.statuses:
        rest = [s for s in p.statuses if s != status]
        found.append((f"Status: {status}", replace(p, statuses=rest)))
    names = {o["id"]: o["name"] for o in portals}
    for pk in p.portals:
        if pk in names:
            rest = [x for x in p.portals if x != pk]
            found.append((f"Portal: {names[pk]}", replace(p, portals=rest)))
    return [{"label": label, "url": "?" + q.build_qs(without)} for label, without in found]


@login_required
def search(request):
    p, qs = _filtered(request)
    extras = q.extra_headers(qs) if p.extra else []
    paginator = Paginator(qs, PAGE_SIZE)
    page = paginator.get_page(request.GET.get("page"))

    columns = []
    for key in p.fields:
        is_current = p.sort == key
        next_dir = "desc" if is_current and p.dir == "asc" else "asc"
        columns.append({
            "label": p.labels[key],
            "url": "?" + q.build_qs(p, sort=key, dir=next_dir),
            "arrow": ("▲" if p.dir == "asc" else "▼") if is_current else "",
        })
    columns += [{"label": name, "url": None, "arrow": ""} for name in extras]

    status_col = p.fields.index("status") if "status" in p.fields else None
    rows = [q.display_cells(job, p.fields, extras) for job in page]
    table = [
        [{"value": v, "pill": status_pill(v) if i == status_col else None} for i, v in enumerate(row)]
        for row in rows
    ]
    portals = q.active_portals()
    selected_statuses = {s.casefold() for s in p.statuses}

    return render(request, "jobsearch/search.html", {
        "p": p,
        "page": page,
        "total": paginator.count,
        "columns": columns,
        "rows": rows,
        "table": table,
        "base_qs": q.build_qs(p),
        "state_tokens": split_states(p.text.get("state", "")),
        "states": [{"abbr": a, "name": n} for a, n in STATES],
        "chips": _chips(p, portals),
        "portal_options": [
            {**o, "checked": o["id"] in p.portals} for o in portals
        ],
        "status_options": [
            {"value": s, "checked": s.casefold() in selected_statuses} for s in q.status_options()
        ],
        "field_options": [
            {"key": k, "label": label, "checked": k in p.fields}
            for k, label in p.labels.items()
        ],
    })


def _safe_text(value):
    """Stop spreadsheet apps from treating imported text as a formula."""
    if isinstance(value, str) and value != q.BLANK and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _export_rows(qs, p, extras):
    for job in qs.iterator(chunk_size=2000):
        yield job, q.display_cells(job, p.fields, extras)


def _filename(ext):
    return f"jobs_{timezone.localtime().strftime('%Y-%m-%d_%H%M')}.{ext}"


@login_required
def export(request, fmt):
    if fmt not in ("csv", "xlsx"):
        raise Http404
    p, qs = _filtered(request)
    extras = q.extra_headers(qs) if p.extra else []
    headers = [_safe_text(p.labels[k]) for k in p.fields] + extras

    if fmt == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response.write("﻿")  # BOM so Excel reads UTF-8 correctly
        writer = csv.writer(response)
        writer.writerow(headers)
        for _job, cells in _export_rows(qs, p, extras):
            writer.writerow([_safe_text(c) for c in cells])
    else:
        wb = Workbook(write_only=True)
        ws = wb.create_sheet("Jobs")
        ws.freeze_panes = "A2"
        ws.append(headers)
        rate_col = p.fields.index("bill_rate") if "bill_rate" in p.fields else None
        for job, cells in _export_rows(qs, p, extras):
            out = []
            for i, value in enumerate(cells):
                if i == rate_col and job.bill_rate is not None:
                    cell = WriteOnlyCell(ws, value=float(job.bill_rate))  # real number in Excel
                else:
                    cell = WriteOnlyCell(ws, value=value)
                    if isinstance(value, str):
                        cell.data_type = "s"  # never a formula, even if it starts with "="
                out.append(cell)
            ws.append(out)
        buf = io.BytesIO()
        wb.save(buf)
        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    response["Content-Disposition"] = f'attachment; filename="{_filename(fmt)}"'
    return response
