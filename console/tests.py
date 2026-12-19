import io

from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from accounts.models import User
from jobsearch.models import DisplaySetting
from portals.models import MappingOption, Portal, StandardField, Status
from sheets.models import ActivityLog, Job, PendingUpload

PAGES = ["m_overview", "m_users", "m_user_add", "m_portals", "m_portal_add", "m_mapping",
         "m_statuses", "m_columns", "m_log"]


def xlsx(headers, *rows):
    wb = Workbook()
    for row in (headers, *rows):
        wb.active.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    buf.name = "jobs.xlsx"
    return buf


class Base(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@x.com", "adminpass123", name="Asha")
        self.user = User.objects.create_user("u@x.com", "userpass123", name="Ravi")
        self.client.login(username="admin@x.com", password="adminpass123")

    def add_option(self, label="Shift"):
        self.client.post(reverse("m_mapping"), {"label": label})
        return MappingOption.objects.get(label=label)

    def save_portal(self, fields, headers, pk=None, name="Portal A"):
        url = reverse("m_portal_edit", args=[pk]) if pk else reverse("m_portal_add")
        return self.client.post(url, {"name": name, "is_active": "on",
                                      "map_field": fields, "map_header": headers}, follow=True)


class AccessTests(Base):
    def test_admin_can_open_every_page(self):
        for name in PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("m_user_edit", args=[self.user.pk])).status_code, 200)

    def test_regular_user_is_refused_and_sees_no_menu(self):
        self.client.login(username="u@x.com", password="userpass123")
        for name in PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.client.post(reverse("m_mapping"), {"label": "X"}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("home")), reverse("m_users"))

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("m_users")).status_code, 302)


class UserPageTests(Base):
    def test_add_user_and_reject_duplicate_email(self):
        data = {"name": "New", "email": "New@X.com", "role": "user",
                "password1": "Str0ng-pass-1", "password2": "Str0ng-pass-1"}
        self.client.post(reverse("m_user_add"), data)
        self.assertTrue(User.objects.get(email="new@x.com").check_password("Str0ng-pass-1"))
        self.assertContains(self.client.post(reverse("m_user_add"), data), "already exists")

    def test_cannot_deactivate_or_demote_self(self):
        self.client.post(reverse("m_user_edit", args=[self.admin.pk]),
                         {"action": "save", "name": "Asha", "email": "admin@x.com", "role": "user"})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.admin.role, "admin")

    def test_deactivate_and_reset_password(self):
        url = reverse("m_user_edit", args=[self.user.pk])
        self.client.post(url, {"action": "save", "name": "Ravi", "email": "u@x.com", "role": "user"})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.client.post(url, {"action": "password", "new_password1": "An0ther-pass-9",
                               "new_password2": "An0ther-pass-9"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("An0ther-pass-9"))


class UserDeleteTests(Base):
    def test_admin_deletes_user_and_history_keeps_the_name(self):
        from sheets.models import Sheet, Action
        portal = Portal.objects.create(name="P1", is_active=True)
        sheet = Sheet.objects.create(portal=portal, uploaded_by=self.user, original_filename="a.xlsx")
        log = ActivityLog.objects.create(user=self.user, action=Action.UPLOAD, portal=portal, portal_name="P1")
        r = self.client.post(reverse("m_user_delete", args=[self.user.pk]), follow=True)
        self.assertContains(r, "Deleted Ravi")
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        sheet.refresh_from_db(); log.refresh_from_db()
        self.assertEqual(sheet.uploader_name, "Ravi")
        self.assertEqual(log.actor_name, "Ravi")
        self.assertContains(self.client.get(reverse("m_log")), "Ravi")
        self.assertContains(self.client.get(reverse("home")), "Ravi")

    def test_cannot_delete_self_and_get_is_refused(self):
        self.client.post(reverse("m_user_delete", args=[self.admin.pk]))
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        self.assertEqual(self.client.get(reverse("m_user_delete", args=[self.user.pk])).status_code, 405)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_regular_user_cannot_delete(self):
        other = User.objects.create_user("o@x.com", "otherpass123", name="Om")
        self.client.logout()
        self.client.login(username="u@x.com", password="userpass123")
        self.assertEqual(self.client.post(reverse("m_user_delete", args=[other.pk])).status_code, 403)
        self.assertTrue(User.objects.filter(pk=other.pk).exists())

    def test_users_page_has_delete_for_others_only(self):
        html = self.client.get(reverse("m_users")).content.decode()
        self.assertIn(reverse("m_user_delete", args=[self.user.pk]), html)
        self.assertNotIn(reverse("m_user_delete", args=[self.admin.pk]), html)


class PortalPageTests(Base):
    def test_mappings_keep_the_submitted_order(self):
        self.save_portal(["status", "job_id", "city"], ["State of job", "Req ID", "Town"])
        portal = Portal.objects.get(name="Portal A")
        self.assertTrue(portal.is_active)
        self.assertEqual([m.standard_field for m in portal.mappings.all()],
                         ["status", "job_id", "city"])
        self.save_portal(["job_id", "status"], ["Req ID", "Status"], pk=portal.pk)
        self.assertEqual([m.standard_field for m in portal.mappings.all()], ["job_id", "status"])

    def test_inactive_without_job_id(self):
        r = self.save_portal(["city"], ["City"])
        self.assertFalse(Portal.objects.get(name="Portal A").is_active)
        self.assertContains(r, "map a column to Job ID first")

    def test_bad_mappings_save_nothing(self):
        r = self.save_portal(["job_id", "city"], ["ID", "id"])
        self.assertContains(r, "used twice")
        self.assertFalse(Portal.objects.exists())
        self.assertContains(self.save_portal(["job_id"], [" "]), "enter the sheet column heading")

    def test_all_options_listed_in_order_for_the_add_all_button(self):
        r = self.client.get(reverse("m_portal_add"))
        self.assertEqual([o["key"] for o in r.context["options"]], list(StandardField.values))


class MappingOptionTests(Base):
    def test_add_reorder_delete(self):
        option = self.add_option()
        self.assertFalse(option.is_builtin)
        self.assertIn(option.key, DisplaySetting.objects.get().default_fields)
        order = list(MappingOption.objects.values_list("pk", flat=True))
        order.insert(len(order) - 2, order.pop())  # drag the new option up two places
        r = self.client.post(reverse("m_mapping_reorder"), {"order": order})
        self.assertEqual(r.status_code, 204)
        self.assertEqual(list(MappingOption.objects.values_list("pk", flat=True)), order)
        stale = self.client.post(reverse("m_mapping_reorder"), {"order": order[:-1]})
        self.assertEqual(stale.status_code, 409)
        self.save_portal(["job_id", option.key], ["ID", "Shift"])
        self.client.post(reverse("m_mapping_delete", args=[option.pk]))
        self.assertFalse(MappingOption.objects.filter(pk=option.pk).exists())
        self.assertEqual(Portal.objects.get().mappings.count(), 1)
        self.assertNotIn(option.key, DisplaySetting.objects.get().default_fields)

    def test_only_job_id_cannot_be_deleted_and_names_are_unique(self):
        job_id = MappingOption.objects.get(key="job_id")
        self.assertEqual(
            self.client.post(reverse("m_mapping_delete", args=[job_id.pk])).status_code, 404)
        for taken in ["city", "Portal", "JOB ID"]:
            r = self.client.post(reverse("m_mapping"), {"label": taken})
            self.assertContains(r, "already exists")

    def test_builtin_can_be_renamed_and_deleted(self):
        self.save_portal(["job_id", "city"], ["ID", "City"])
        city = MappingOption.objects.get(key="city")
        self.client.post(reverse("m_mapping_rename", args=[city.pk]), {"label": "Town"})
        r = self.client.get(reverse("search"))
        self.assertContains(r, "Town")
        self.assertEqual(r.context["p"].labels["city"], "Town")
        clash = self.client.post(reverse("m_mapping_rename", args=[city.pk]), {"label": "job id"}, follow=True)
        self.assertContains(clash, "already exists")
        self.client.post(reverse("m_mapping_delete", args=[city.pk]))
        self.assertEqual(Portal.objects.get().mappings.count(), 1)
        r = self.client.get(reverse("search"), {"city": "Indore"})
        self.assertNotIn("city", r.context["p"].labels)
        self.assertNotContains(r, 'name="city"')
        self.assertNotIn("city", DisplaySetting.objects.get().default_fields)
        # the name can be used again, as a new option
        self.assertEqual(self.client.post(reverse("m_mapping"), {"label": "City"}).status_code, 302)

    def test_page_has_no_capsules_or_arrows(self):
        r = self.client.get(reverse("m_mapping"))
        for text in ("Built-in", "Added by you", "↑", "↓"):
            self.assertNotContains(r, text)
        self.assertContains(r, "data-handle")

    def test_custom_option_reaches_preview_search_sort_and_export(self):
        # The user has already chosen their columns before the option exists.
        self.client.get(reverse("search"), {"fields": ["job_id"]})
        option = self.add_option()
        self.save_portal(["job_id", option.key], ["ID", "Shift Type"])
        portal = Portal.objects.get()
        self.client.post(reverse("upload", args=[portal.pk]),
                         {"file": xlsx(["ID", "Shift Type"], ["1", "Night"], ["2", "Day"])})
        pending = PendingUpload.objects.get()
        self.assertContains(self.client.get(reverse("upload_preview", args=[pending.pk])), "Night")
        self.client.post(reverse("upload_confirm", args=[pending.pk]))
        self.assertEqual(Job.objects.get(job_id="1").custom, {option.key: "Night"})

        r = self.client.get(reverse("search"))
        self.assertEqual([c["label"] for c in r.context["columns"]], ["Job ID", "Shift"])
        r = self.client.get(reverse("search"), {"fields": ["job_id", option.key], "sort": option.key})
        self.assertEqual(r.context["rows"], [["2", "Day"], ["1", "Night"]])
        csv = self.client.get(reverse("search_export", args=["csv"]),
                              {"fields": ["job_id", option.key]}).content.decode("utf-8-sig")
        self.assertIn("Job ID,Shift", csv)
        self.assertIn("1,Night", csv)


class StatusAndSystemTests(Base):
    def test_status_add_rename_move_delete(self):
        self.client.post(reverse("m_statuses"), {"value": "Draft"})
        draft = Status.objects.get(value="Draft")
        self.client.post(reverse("m_statuses"), {"pk": draft.pk, "value": "Drafted"})
        order = list(Status.objects.values_list("pk", flat=True))
        order.insert(len(order) - 2, order.pop())
        self.assertEqual(self.client.post(reverse("m_status_reorder"), {"order": order}).status_code, 204)
        self.assertEqual(list(Status.objects.values_list("pk", flat=True)), order)
        self.assertNotContains(self.client.get(reverse("m_statuses")), "↑")
        self.client.post(reverse("m_status_delete", args=[draft.pk]))
        self.assertEqual(Status.objects.count(), 5)

    def test_default_columns(self):
        self.client.post(reverse("m_columns"), {"default_fields": ["city", "job_id"]})
        self.assertEqual(DisplaySetting.objects.get().default_fields, ["job_id", "city"])
        self.assertContains(self.client.post(reverse("m_columns"), {}), "at least one column")

    def test_log_filters_and_bad_dates(self):
        ActivityLog.objects.create(user=self.admin, action="upload", portal_name="Portal A")
        ActivityLog.objects.create(user=self.user, action="delete", portal_name="Portal B")
        r = self.client.get(reverse("m_log"), {"action": "delete", "start": "2026-02-30"})
        self.assertEqual([e.portal_name for e in r.context["page"]], ["Portal B"])

    def test_old_admin_hides_groups(self):
        self.assertEqual(self.client.get("/admin/auth/group/").status_code, 404)
