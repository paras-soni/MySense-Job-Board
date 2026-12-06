"""Upload / replace / delete rules. Every view goes through these, so the rules are
enforced on the server and not only by hiding buttons."""
import threading
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

from django.db import OperationalError, transaction
from django.utils import timezone

from portals.models import Portal
from .models import Action, ActivityLog, Job, PendingUpload, Sheet
from .parser import parse_workbook

PENDING_TTL = timedelta(hours=24)
BATCH = 1000


class ActionError(Exception):
    """A rule was broken; the message is safe to show to the user."""


class BusyError(ActionError):
    """Another write is in progress. Nothing was saved; the user can retry."""


BUSY_MESSAGE = (
    "Another upload is in progress right now, so your sheet was not uploaded. "
    "Please wait a few seconds and retry."
)

# One upload at a time. Valid because serve.py runs a single process with many threads.
_upload_lock = threading.Lock()


@contextmanager
def _busy_if_locked(message=BUSY_MESSAGE):
    """Turn SQLite's "database is locked" into a friendly BusyError."""
    try:
        yield
    except OperationalError as e:
        if "locked" not in str(e).lower():
            raise
        raise BusyError(message) from e


def current_sheet(portal):
    return Sheet.objects.filter(portal=portal).first()


def purge_old_pending():
    PendingUpload.objects.filter(created_at__lt=timezone.now() - PENDING_TTL).delete()


def create_preview(user, portal, uploaded_file):
    """Parse the file and store the preview. Raises ActionError / ParseError."""
    if not portal.is_active:
        raise ActionError("This portal is not active.")
    sheet = current_sheet(portal)
    name = uploaded_file.name or "upload.xlsx"
    if not name.lower().endswith(".xlsx"):
        raise ActionError("Only .xlsx files are accepted.")

    mappings = list(portal.mappings.values_list("source_header", "standard_field"))
    result = parse_workbook(uploaded_file, mappings)

    with _busy_if_locked(), transaction.atomic():
        purge_old_pending()
        PendingUpload.objects.filter(user=user, portal=portal).delete()
        return PendingUpload.objects.create(
            user=user,
            portal=portal,
            filename=name[:255],
            payload={"rows": result.rows, "stats": result.stats()},
            base_sheet_id=sheet.pk if sheet else None,
        )


def apply_upload(user, pending):
    """Confirm a preview, one upload at a time. Raises BusyError if another is running."""
    if not _upload_lock.acquire(blocking=False):
        raise BusyError(BUSY_MESSAGE)
    try:
        with _busy_if_locked():
            return _apply_upload(user, pending)
    finally:
        _upload_lock.release()


def _apply_upload(user, pending):
    """Confirm a preview. All-or-nothing: on any failure the old sheet stays intact."""
    with transaction.atomic():
        portal = Portal.objects.select_for_update().get(pk=pending.portal_id)
        if not portal.is_active:
            raise ActionError("This portal is not active.")
        sheet = current_sheet(portal)
        if (sheet.pk if sheet else None) != pending.base_sheet_id:
            raise ActionError(
                "This portal's sheet changed after you made the preview. "
                "Please upload the file again."
            )
        rows = pending.payload["rows"]
        stats = pending.payload["stats"]
        old_count = sheet.job_count if sheet else None
        if sheet:
            sheet.delete()  # hard delete: cascades to its jobs

        new_sheet = Sheet.objects.create(
            portal=portal,
            uploaded_by=user,
            uploaded_by_admin=user.is_admin,
            original_filename=pending.filename,
            job_count=len(rows),
            duplicates_skipped=stats["duplicates_skipped"],
            missing_id_skipped=stats["missing_id_skipped"],
        )
        Job.objects.bulk_create(
            (
                Job(
                    sheet=new_sheet,
                    portal=portal,
                    job_id=r["job_id"],
                    degree=r["degree"],
                    job_title=r["job_title"],
                    specialty=r["specialty"],
                    city=r["city"],
                    state=r["state"],
                    bill_rate=None if r["bill_rate"] is None else Decimal(r["bill_rate"]),
                    status=r["status"],
                    extra=r["extra"],
                    custom=r.get("custom", {}),  # previews made before an upgrade lack it
                )
                for r in rows
            ),
            batch_size=BATCH,
        )
        if sheet is None:
            action, details = Action.UPLOAD, f"{len(rows)} jobs ({pending.filename})"
        else:
            action = Action.REPLACE
            details = f"{old_count} → {len(rows)} jobs ({pending.filename})"
        ActivityLog.objects.create(
            user=user, action=action, portal=portal, portal_name=portal.name, details=details
        )
        pending.delete()
    return new_sheet, old_count


DELETE_BUSY_MESSAGE = "An upload is in progress, so nothing was deleted. Please try again."


def _require_admin(user):
    if not user.is_admin:
        raise ActionError("Only admins can delete sheets.")


def delete_sheet(user, portal):
    _require_admin(user)
    with _busy_if_locked(DELETE_BUSY_MESSAGE), transaction.atomic():
        portal = Portal.objects.select_for_update().get(pk=portal.pk)
        sheet = current_sheet(portal)
        if sheet is None:
            raise ActionError("This portal has no sheet to delete.")
        count = sheet.job_count
        sheet.delete()
        ActivityLog.objects.create(
            user=user, action=Action.DELETE, portal=portal, portal_name=portal.name,
            details=f"{count} jobs deleted",
        )
    return count


def delete_all_sheets(user):
    _require_admin(user)
    with _busy_if_locked(DELETE_BUSY_MESSAGE), transaction.atomic():
        sheets = list(Sheet.objects.all())
        if not sheets:
            raise ActionError("There are no sheets to delete.")
        jobs = sum(s.job_count for s in sheets)
        Sheet.objects.filter(pk__in=[s.pk for s in sheets]).delete()
        ActivityLog.objects.create(
            user=user, action=Action.DELETE_ALL,
            details=f"{len(sheets)} sheets, {jobs} jobs deleted",
        )
    return len(sheets), jobs
