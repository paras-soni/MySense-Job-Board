from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from jobsheets.ui import status_pill
from portals.models import MappingOption, Portal, StandardField
from . import services
from .models import PendingUpload, Sheet
from .parser import ParseError, format_rate
from .services import ActionError, BusyError

PREVIEW_ROWS = 20
PREVIEW_COLUMNS = [
    ("job_id", "Job ID"), ("job_title", "Job title"), ("degree", "Degree"),
    ("specialty", "Specialty"), ("city", "City"), ("state", "State"),
    ("bill_rate", "Bill rate"), ("status", "Status"),
]


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_admin:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


@login_required
def sheets_home(request):
    sheets = {s.portal_id: s for s in Sheet.objects.select_related("uploaded_by")}
    rows = []
    for portal in Portal.objects.filter(is_active=True):
        rows.append({"portal": portal, "sheet": sheets.get(portal.pk)})
    uploaded = [r["sheet"] for r in rows if r["sheet"]]
    summary = {
        "portals": len(rows),
        "uploaded": len(uploaded),
        "empty": len(rows) - len(uploaded),
        "jobs": sum(s.job_count for s in uploaded),
    }
    return render(request, "sheets/home.html", {
        "rows": rows, "has_sheets": bool(sheets), "summary": summary,
    })


@login_required
def upload(request, portal_id):
    portal = get_object_or_404(Portal, pk=portal_id, is_active=True)
    sheet = services.current_sheet(portal)
    error = None
    busy = False
    if request.method == "POST":
        f = request.FILES.get("file")
        if not f:
            error = "Choose an .xlsx file first."
        else:
            try:
                pending = services.create_preview(request.user, portal, f)
                return redirect("upload_preview", pk=pending.pk)
            except BusyError:
                busy = True
            except (ParseError, ActionError) as e:
                error = str(e)
    return render(request, "sheets/upload.html", {
        "portal": portal, "sheet": sheet, "error": error,
        "busy": busy, "busy_message": services.BUSY_MESSAGE,
    })


@login_required
def preview(request, pk):
    pending = get_object_or_404(PendingUpload, pk=pk, user=request.user)
    sheet = services.current_sheet(pending.portal)
    payload = pending.payload
    rows = payload["rows"][:PREVIEW_ROWS]
    table = [
        [
            {
                "value": format_rate(r[key]) if key == "bill_rate" else r[key],
                "pill": status_pill(r[key]) if key == "status" else None,
            }
            for key, _ in PREVIEW_COLUMNS
        ]
        for r in rows
    ]
    labels = MappingOption.labels()
    custom = [
        (key, labels[key])
        for key in pending.portal.mappings.values_list("standard_field", flat=True)
        if key in labels and key not in StandardField.values
    ]
    for row, source in zip(table, rows):
        row.extend(
            {"value": source.get("custom", {}).get(key, "-"), "pill": None} for key, _ in custom
        )
    stats = {**payload["stats"]}
    stats["missing_columns"] = [labels.get(k, k) for k in stats["missing_columns"]]
    new_count = stats["job_count"]
    if sheet:
        message = (
            f"This will permanently delete the current {pending.portal.name} sheet "
            f"({sheet.job_count} jobs) and replace it with the new file ({new_count} jobs)."
        )
    else:
        message = f"Upload {new_count} jobs to {pending.portal.name}?"
    return render(request, "sheets/preview.html", {
        "pending": pending, "portal": pending.portal, "sheet": sheet, "stats": stats,
        "columns": [label for _, label in PREVIEW_COLUMNS + custom], "table": table,
        "shown": len(table), "confirm_message": message,
        "busy": request.GET.get("busy") == "1", "busy_message": services.BUSY_MESSAGE,
    })


@require_POST
@login_required
def confirm(request, pk):
    pending = get_object_or_404(PendingUpload, pk=pk, user=request.user)
    try:
        sheet, old_count = services.apply_upload(request.user, pending)
    except BusyError:
        # The preview is kept, so "Retry" can confirm it again.
        return redirect(reverse("upload_preview", args=[pending.pk]) + "?busy=1")
    except ActionError as e:
        messages.error(request, str(e))
        return redirect("home")
    verb = "Uploaded" if old_count is None else "Replaced"
    messages.success(request, f"{verb} {sheet.portal.name}: {sheet.job_count} jobs.")
    return redirect("home")


@require_POST
@login_required
def cancel(request, pk):
    PendingUpload.objects.filter(pk=pk, user=request.user).delete()
    return redirect("home")


@require_POST
@admin_required
def delete_sheet(request, portal_id):
    portal = get_object_or_404(Portal, pk=portal_id)
    try:
        count = services.delete_sheet(request.user, portal)
        messages.success(request, f"Deleted the {portal.name} sheet ({count} jobs).")
    except ActionError as e:
        messages.error(request, str(e))
    return redirect("home")


@require_POST
@admin_required
def delete_all(request):
    if request.POST.get("confirm_text", "").strip() != "DELETE":
        messages.error(request, "Nothing was deleted: you must type DELETE to confirm.")
        return redirect("home")
    try:
        sheets, jobs = services.delete_all_sheets(request.user)
        messages.success(request, f"Deleted {sheets} sheets ({jobs} jobs).")
    except ActionError as e:
        messages.error(request, str(e))
    return redirect("home")
