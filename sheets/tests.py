import io
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from accounts.models import User
from portals.models import Portal, PortalMapping
from . import services
from .models import ActivityLog, Job, PendingUpload, Sheet
from .parser import ParseError, format_rate, parse_rate, parse_workbook

HEADERS = ["Req ID", "Title", "Degree", "Specialty", "City", "State", "Rate", "Status"]


def make_xlsx(rows, headers=HEADERS, name="jobs.xlsx"):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(
        name, buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def make_portal(name="Portal A", active=True):
    p = Portal.objects.create(name=name, is_active=active)
    for header, field in [
        ("Req ID", "job_id"), ("Title", "job_title"), ("Degree", "degree"),
        ("Specialty", "specialty"), ("City", "city"), ("State", "state"),
        ("Rate", "bill_rate"), ("Status", "status"),
    ]:
        PortalMapping.objects.create(portal=p, source_header=header, standard_field=field)
    return p


def mappings(portal):
    return list(portal.mappings.values_list("source_header", "standard_field"))


class ParserTests(TestCase):
    def setUp(self):
        self.portal = make_portal()

    def parse(self, rows, headers=HEADERS):
        return parse_workbook(make_xlsx(rows, headers), mappings(self.portal))

    def test_basic_row(self):
        res = self.parse([["J1", "Nurse", "BSN", "ICU", "Indore", "MP", 55, "Open"]])
        self.assertEqual(len(res.rows), 1)
        r = res.rows[0]
        self.assertEqual((r["job_id"], r["job_title"], r["city"], r["status"]),
                         ("J1", "Nurse", "Indore", "Open"))
        self.assertEqual(r["bill_rate"], "55.00")

    def test_column_order_and_header_case_do_not_matter(self):
        headers = ["status", " CITY ", "req id"]
        res = self.parse([["Open", "Indore", "J1"]], headers)
        self.assertEqual(res.rows[0]["job_id"], "J1")
        self.assertEqual(res.rows[0]["city"], "Indore")
        self.assertEqual(res.rows[0]["status"], "Open")
        self.assertEqual(res.rows[0]["degree"], "-")

    def test_missing_job_id_column_rejects_file(self):
        with self.assertRaises(ParseError):
            self.parse([["Nurse"]], ["Title"])

    def test_missing_other_columns_become_dash_and_are_reported(self):
        res = self.parse([["J1"]], ["Req ID"])
        self.assertEqual(res.rows[0]["specialty"], "-")
        self.assertIn("specialty", res.missing_columns)
        self.assertNotIn("job_id", res.missing_columns)

    def test_blank_cells_become_dash(self):
        res = self.parse([["J1", None, "", "  ", "Indore", None, None, None]])
        r = res.rows[0]
        self.assertEqual([r["job_title"], r["degree"], r["specialty"], r["state"], r["status"]],
                         ["-"] * 5)
        self.assertIsNone(r["bill_rate"])

    def test_duplicates_keep_first_and_are_counted(self):
        res = self.parse([["J1", "First"], ["J2", "x"], ["J1", "Second"]], HEADERS[:2])
        self.assertEqual([r["job_id"] for r in res.rows], ["J1", "J2"])
        self.assertEqual(res.rows[0]["job_title"], "First")
        self.assertEqual(res.duplicates_skipped, 1)

    def test_missing_job_id_rows_skipped_and_blank_lines_ignored(self):
        res = self.parse([["J1", "a"], [None, "no id"], [None, None], ["J2", "b"]], HEADERS[:2])
        self.assertEqual(len(res.rows), 2)
        self.assertEqual(res.missing_id_skipped, 1)

    def test_numeric_job_ids_have_no_decimal_suffix(self):
        res = self.parse([[12345, "a"], [67890.0, "b"]], HEADERS[:2])
        self.assertEqual([r["job_id"] for r in res.rows], ["12345", "67890"])

    def test_extra_columns_kept(self):
        res = self.parse([["J1", "a", "Remote"]], ["Req ID", "Title", "Work Mode"])
        self.assertEqual(res.rows[0]["extra"], {"Work Mode": "Remote"})
        self.assertEqual(res.extra_headers, ["Work Mode"])

    def test_not_an_xlsx(self):
        with self.assertRaises(ParseError):
            parse_workbook(io.BytesIO(b"not a spreadsheet"), mappings(self.portal))

    def test_bill_rate_parsing(self):
        for raw, expected in [(55, "55.00"), (55.5, "55.50"), ("$55", "55.00"),
                              ("1,200", "1200.00"), (" 60.25 ", "60.25"), (0, "0.00")]:
            self.assertEqual(str(parse_rate(raw)), expected, raw)
        for bad in ["60-70", "abc", "", None, -5, "N/A", True, "$", "1e5"]:
            self.assertIsNone(parse_rate(bad), bad)

    def test_format_rate(self):
        self.assertEqual(format_rate("55.00"), "55")
        self.assertEqual(format_rate("55.50"), "55.5")
        self.assertEqual(format_rate("1200.00"), "1200")
        self.assertEqual(format_rate(Decimal("60.25")), "60.25")
        self.assertEqual(format_rate(None), "-")


class FlowBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@x.com", "adminpass123", name="Asha")
        self.u1 = User.objects.create_user("u1@x.com", "userpass123", name="Ravi")
        self.u2 = User.objects.create_user("u2@x.com", "userpass123", name="Uma")
        self.portal = make_portal("Portal A")
        self.portal2 = make_portal("Portal B")
        self.inactive = make_portal("Portal C", active=False)

    def login(self, user):
        self.client.logout()
        pw = "adminpass123" if user.is_admin else "userpass123"
        self.assertTrue(self.client.login(username=user.email, password=pw))

    def upload(self, user, portal, rows, confirm=True):
        """Full flow through the views. Returns the confirm response (or preview response)."""
        self.login(user)
        r = self.client.post(reverse("upload", args=[portal.pk]),
                             {"file": make_xlsx(rows)})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None))
        pending = PendingUpload.objects.get(user=user, portal=portal)
        self.assertEqual(r["Location"], reverse("upload_preview", args=[pending.pk]))
        if not confirm:
            return pending
        return self.client.post(reverse("upload_confirm", args=[pending.pk]), follow=True)

    def rows(self, n, prefix="J"):
        return [[f"{prefix}{i}", f"Title {i}", "BSN", "ICU", "Indore", "MP", 50 + i, "Open"]
                for i in range(n)]


class UploadFlowTests(FlowBase):
    def test_login_required(self):
        for url in [reverse("home"), reverse("upload", args=[self.portal.pk])]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn(reverse("login"), r["Location"])

    def test_home_lists_active_portals_only(self):
        self.login(self.u1)
        r = self.client.get(reverse("home"))
        self.assertContains(r, "Portal A")
        self.assertContains(r, "Portal B")
        self.assertNotContains(r, "Portal C")

    def test_home_summary_counts(self):
        self.upload(self.u1, self.portal, self.rows(5))
        summary = self.client.get(reverse("home")).context["summary"]
        self.assertEqual(summary, {"portals": 2, "uploaded": 1, "empty": 1, "jobs": 5})

    def test_user_uploads_to_empty_portal(self):
        r = self.upload(self.u1, self.portal, self.rows(5))
        self.assertContains(r, "Uploaded Portal A: 5 jobs.")
        sheet = Sheet.objects.get(portal=self.portal)
        self.assertEqual((sheet.uploaded_by, sheet.job_count, sheet.uploaded_by_admin),
                         (self.u1, 5, False))
        self.assertEqual(Job.objects.filter(portal=self.portal).count(), 5)
        self.assertFalse(PendingUpload.objects.exists())
        log = ActivityLog.objects.get()
        self.assertEqual((log.user, log.action, log.portal_name), (self.u1, "upload", "Portal A"))

    def test_preview_shows_counts_and_rows(self):
        pending = self.upload(self.u1, self.portal, self.rows(30) + [["J1", "dup"]], confirm=False)
        r = self.client.get(reverse("upload_preview", args=[pending.pk]))
        self.assertContains(r, "Upload 30 jobs to Portal A?")
        self.assertContains(r, "Showing the first 20 of 30 jobs")
        self.assertContains(r, "duplicate IDs skipped")
        self.assertEqual(Sheet.objects.count(), 0)  # nothing saved before confirm

    def test_bill_rate_displayed_as_plain_number(self):
        pending = self.upload(self.u1, self.portal, [["J1", "T", "d", "s", "c", "st", 55, "Open"]],
                              confirm=False)
        r = self.client.get(reverse("upload_preview", args=[pending.pk]))
        self.assertContains(r, "<td>55</td>", html=True)
        self.assertNotContains(r, "55.00")

    def test_preview_belongs_to_the_uploader(self):
        pending = self.upload(self.u1, self.portal, self.rows(2), confirm=False)
        self.login(self.u2)
        self.assertEqual(self.client.get(reverse("upload_preview", args=[pending.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("upload_confirm", args=[pending.pk])).status_code, 404)

    def test_user_can_replace_user_sheet_and_old_jobs_are_hard_deleted(self):
        self.upload(self.u1, self.portal, self.rows(5))
        old_jobs = set(Job.objects.values_list("pk", flat=True))
        r = self.upload(self.u2, self.portal, self.rows(3, prefix="N"))
        self.assertContains(r, "Replaced Portal A: 3 jobs.")
        self.assertEqual(Sheet.objects.count(), 1)
        self.assertEqual(Sheet.objects.get().uploaded_by, self.u2)
        self.assertFalse(Job.objects.filter(pk__in=old_jobs).exists())
        self.assertEqual(sorted(Job.objects.values_list("job_id", flat=True)), ["N0", "N1", "N2"])
        log = ActivityLog.objects.first()
        self.assertEqual((log.action, log.user), ("replace", self.u2))
        self.assertIn("5 → 3", log.details)

    def test_replace_preview_message_names_old_and_new_counts(self):
        self.upload(self.u1, self.portal, self.rows(5))
        pending = self.upload(self.u2, self.portal, self.rows(3), confirm=False)
        r = self.client.get(reverse("upload_preview", args=[pending.pk]))
        self.assertContains(r, "current Portal A sheet (5 jobs)")
        self.assertContains(r, "new file (3 jobs)")

    def test_same_job_id_allowed_on_different_portals(self):
        self.upload(self.u1, self.portal, [["J1", "a"]])
        self.upload(self.u1, self.portal2, [["J1", "b"]])
        self.assertEqual(Job.objects.filter(job_id="J1").count(), 2)

    def test_user_can_replace_an_admin_uploaded_sheet(self):
        self.upload(self.admin, self.portal, self.rows(4))
        self.assertTrue(Sheet.objects.get().uploaded_by_admin)
        self.login(self.u1)
        home = self.client.get(reverse("home"))
        self.assertNotContains(home, "Locked")
        self.assertContains(home, "Edit")
        self.assertNotContains(home, "Admin sheet")
        self.assertEqual(self.client.get(reverse("upload", args=[self.portal.pk])).status_code, 200)
        r = self.upload(self.u1, self.portal, self.rows(2, prefix="N"))
        self.assertContains(r, "Replaced Portal A: 2 jobs.")
        sheet = Sheet.objects.get()
        self.assertEqual((sheet.uploaded_by, sheet.uploaded_by_admin, sheet.job_count),
                         (self.u1, False, 2))
        self.assertEqual(sorted(Job.objects.values_list("job_id", flat=True)), ["N0", "N1"])
        log = ActivityLog.objects.first()
        self.assertEqual((log.action, log.user), ("replace", self.u1))
        self.assertIn("4 → 2", log.details)

    def test_stale_preview_does_not_overwrite_a_newer_sheet(self):
        pending = self.upload(self.u1, self.portal, self.rows(2), confirm=False)
        self.upload(self.admin, self.portal, self.rows(4))
        self.login(self.u1)
        r = self.client.post(reverse("upload_confirm", args=[pending.pk]), follow=True)
        self.assertContains(r, "changed after you made the preview")
        self.assertEqual(Job.objects.count(), 4)

    def test_simultaneous_upload_is_refused_and_can_be_retried(self):
        pending = self.upload(self.u1, self.portal, self.rows(2), confirm=False)
        url = reverse("upload_confirm", args=[pending.pk])
        with services._upload_lock:  # someone else's upload is running
            r = self.client.post(url, follow=True)
        self.assertContains(r, "Upload not completed")
        self.assertContains(r, "Retry upload")
        self.assertEqual(Sheet.objects.count(), 0)
        self.assertTrue(PendingUpload.objects.filter(pk=pending.pk).exists())
        r = self.client.post(url, follow=True)
        self.assertContains(r, "Uploaded Portal A: 2 jobs.")

    def test_locked_database_is_reported_as_busy_and_lock_is_released(self):
        pending = self.upload(self.u1, self.portal, self.rows(2), confirm=False)
        with mock.patch("sheets.services.Job.objects.bulk_create",
                        side_effect=OperationalError("database is locked")):
            with self.assertRaises(services.BusyError):
                services.apply_upload(self.u1, pending)
        self.assertEqual(Sheet.objects.count(), 0)
        self.assertFalse(services._upload_lock.locked())

    def test_locked_database_at_preview_shows_popup(self):
        self.login(self.u1)
        with mock.patch("sheets.services.purge_old_pending",
                        side_effect=OperationalError("database is locked")):
            r = self.client.post(reverse("upload", args=[self.portal.pk]),
                                 {"file": make_xlsx(self.rows(1))})
        self.assertContains(r, "Upload not completed")
        self.assertFalse(PendingUpload.objects.exists())

    def test_admin_can_replace_a_user_sheet_and_an_admin_sheet(self):
        self.upload(self.u1, self.portal, self.rows(2))
        self.upload(self.admin, self.portal, self.rows(3))
        self.assertTrue(Sheet.objects.get().uploaded_by_admin)
        self.upload(self.admin, self.portal, self.rows(1))
        self.assertEqual(Job.objects.count(), 1)

    def test_inactive_portal_rejected(self):
        self.login(self.u1)
        self.assertEqual(self.client.get(reverse("upload", args=[self.inactive.pk])).status_code, 404)

    def test_non_xlsx_and_bad_files_show_errors_without_saving(self):
        self.login(self.u1)
        url = reverse("upload", args=[self.portal.pk])
        r = self.client.post(url, {"file": SimpleUploadedFile("jobs.csv", b"a,b\n1,2")})
        self.assertContains(r, "Only .xlsx files are accepted.")
        r = self.client.post(url, {"file": SimpleUploadedFile("jobs.xlsx", b"garbage")})
        self.assertContains(r, "Could not read this file")
        r = self.client.post(url, {"file": make_xlsx([["x"]], headers=["Wrong"])})
        self.assertContains(r, "was not found in row 1")
        self.assertFalse(PendingUpload.objects.exists())

    def test_failed_import_rolls_back_and_keeps_old_sheet(self):
        self.upload(self.u1, self.portal, self.rows(5))
        pending = self.upload(self.u2, self.portal, self.rows(3, prefix="N"), confirm=False)
        with mock.patch("sheets.services.Job.objects.bulk_create", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                services.apply_upload(self.u2, pending)
        self.assertEqual(Sheet.objects.get().uploaded_by, self.u1)
        self.assertEqual(Job.objects.count(), 5)
        self.assertEqual(ActivityLog.objects.count(), 1)  # only the original upload
        # Retry now works.
        pending.refresh_from_db()
        services.apply_upload(self.u2, pending)
        self.assertEqual(Job.objects.count(), 3)

    def test_cancel_removes_pending(self):
        pending = self.upload(self.u1, self.portal, self.rows(2), confirm=False)
        self.client.post(reverse("upload_cancel", args=[pending.pk]))
        self.assertFalse(PendingUpload.objects.exists())

    def test_empty_file_cannot_be_confirmed(self):
        pending = self.upload(self.u1, self.portal, [], confirm=False)
        r = self.client.get(reverse("upload_preview", args=[pending.pk]))
        self.assertContains(r, "No importable rows")

    def test_large_file(self):
        rows = [[f"ID{i}", "T", "d", "s", "c", "st", 50, "Open"] for i in range(6000)]
        self.upload(self.u1, self.portal, rows)
        self.assertEqual(Job.objects.filter(portal=self.portal).count(), 6000)

    def test_old_pending_previews_are_purged(self):
        from datetime import timedelta
        from django.utils import timezone
        old = self.upload(self.u2, self.portal2, self.rows(1), confirm=False)
        PendingUpload.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))
        self.upload(self.u1, self.portal, self.rows(1), confirm=False)
        self.assertFalse(PendingUpload.objects.filter(pk=old.pk).exists())


class DeleteTests(FlowBase):
    def setUp(self):
        super().setUp()
        self.upload(self.u1, self.portal, self.rows(5))
        self.upload(self.admin, self.portal2, self.rows(3))

    def test_users_cannot_delete(self):
        self.login(self.u1)
        r = self.client.post(reverse("sheet_delete", args=[self.portal.pk]))
        self.assertEqual(r.status_code, 403)
        r = self.client.post(reverse("sheets_delete_all"), {"confirm_text": "DELETE"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Sheet.objects.count(), 2)

    def test_delete_buttons_only_visible_to_admins(self):
        self.login(self.u1)
        self.assertNotContains(self.client.get(reverse("home")), "Delete all sheets")
        self.login(self.admin)
        home = self.client.get(reverse("home"))
        self.assertContains(home, "Delete all sheets")
        self.assertContains(home, reverse("sheet_delete", args=[self.portal.pk]))

    def test_delete_requires_post(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("sheet_delete", args=[self.portal.pk])).status_code, 405)

    def test_admin_deletes_one_portal_and_it_reopens_for_upload(self):
        self.login(self.admin)
        r = self.client.post(reverse("sheet_delete", args=[self.portal.pk]), follow=True)
        self.assertContains(r, "Deleted the Portal A sheet (5 jobs)")
        self.assertFalse(Sheet.objects.filter(portal=self.portal).exists())
        self.assertFalse(Job.objects.filter(portal=self.portal).exists())
        self.assertEqual(Job.objects.filter(portal=self.portal2).count(), 3)
        self.assertEqual(ActivityLog.objects.first().action, "delete")
        self.upload(self.u2, self.portal, self.rows(2))  # empty again, so any user can upload
        self.assertEqual(Sheet.objects.get(portal=self.portal).uploaded_by, self.u2)

    def test_deleting_an_empty_portal_is_a_friendly_error(self):
        self.login(self.admin)
        self.client.post(reverse("sheet_delete", args=[self.portal.pk]))
        r = self.client.post(reverse("sheet_delete", args=[self.portal.pk]), follow=True)
        self.assertContains(r, "no sheet to delete")

    def test_delete_all_requires_typing_delete(self):
        self.login(self.admin)
        for text in ["", "delete", "DELET", None]:
            data = {} if text is None else {"confirm_text": text}
            r = self.client.post(reverse("sheets_delete_all"), data, follow=True)
            self.assertContains(r, "you must type DELETE")
        self.assertEqual(Sheet.objects.count(), 2)

    def test_delete_all(self):
        self.login(self.admin)
        r = self.client.post(reverse("sheets_delete_all"), {"confirm_text": "DELETE"}, follow=True)
        self.assertContains(r, "Deleted 2 sheets (8 jobs)")
        self.assertEqual((Sheet.objects.count(), Job.objects.count()), (0, 0))
        log = ActivityLog.objects.first()
        self.assertEqual(log.action, "delete_all")
        self.assertIn("2 sheets, 8 jobs", log.details)


class ActivityLogAdminTests(FlowBase):
    def test_admin_sees_who_did_what_and_it_is_read_only(self):
        self.upload(self.u1, self.portal, self.rows(2))
        self.login(self.admin)
        r = self.client.get("/admin/sheets/activitylog/")
        self.assertContains(r, "Ravi")
        self.assertContains(r, "Portal A")
        self.assertEqual(self.client.get("/admin/sheets/activitylog/add/").status_code, 403)
        log = ActivityLog.objects.get()
        self.assertEqual(self.client.post(f"/admin/sheets/activitylog/{log.pk}/delete/").status_code, 403)

    def test_log_survives_portal_deletion(self):
        self.upload(self.u1, self.portal, self.rows(2))
        self.portal.delete()
        log = ActivityLog.objects.get()
        self.assertIsNone(log.portal)
        self.assertEqual(log.portal_name, "Portal A")
