from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from portals.models import Portal
from . import services
from .models import PendingUpload, Sheet
from .parser import ParseError, format_rate
from .services import ActionError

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
        sheet = sheets.get(portal.pk)
        rows.append({
            "portal": portal,
            "sheet": sheet,
        })
    return render(request, "sheets/home.html", {"rows": rows, "has_sheets": bool(sheets)})


@login_required
def upload(request, portal_id):
    portal = get_object_or_404(Portal, pk=portal_id, is_active=True)
    sheet = services.current_sheet(portal)

    error = None
    if request.method == "POST":
        f = request.FILES.get("file")
        if not f:
            error = "Choose an .xlsx file first."
        else:
            try:
                pending = services.create_preview(request.user, portal, f)
                return redirect("upload_preview", pk=pending.pk)
            except (ParseError, ActionError) as e:
                error = str(e)
    return render(request, "sheets/upload.html", {"portal": portal, "sheet": sheet, "error": error})


@login_required
def preview(request, pk):
    pending = get_object_or_404(PendingUpload, pk=pk, user=request.user)
    sheet = services.current_sheet(pending.portal)
    payload = pending.payload
    rows = payload["rows"][:PREVIEW_ROWS]
    table = [
        [format_rate(r[key]) if key == "bill_rate" else r[key] for key, _ in PREVIEW_COLUMNS]
        for r in rows
    ]
    stats = payload["stats"]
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
        "columns": [label for _, label in PREVIEW_COLUMNS], "table": table,
        "shown": len(table), "confirm_message": message,
    })


@require_POST
@login_required
def confirm(request, pk):
    pending = get_object_or_404(PendingUpload, pk=pk, user=request.user)
    try:
        sheet, old_count = services.apply_upload(request.user, pending)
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
