import csv
import io
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from accounts.models import User
from portals.models import Portal
from sheets.models import Job, Sheet
from .models import DisplaySetting

ALL_LABELS = ["Portal", "Job ID", "Job title", "Degree", "Specialty", "City", "State",
              "Bill rate", "Status"]


class SearchBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@x.com", "adminpass123", name="Asha")
        self.user = User.objects.create_user("u@x.com", "userpass123", name="Ravi")
        self.pa = Portal.objects.create(name="Portal A", is_active=True)
        self.pb = Portal.objects.create(name="Portal B", is_active=True)
        self.pc = Portal.objects.create(name="Portal C", is_active=False)
        self.sheets = {
            p.pk: Sheet.objects.create(portal=p, uploaded_by=self.user, original_filename="x.xlsx")
            for p in (self.pa, self.pb, self.pc)
        }
        self.client.login(username="u@x.com", password="userpass123")

    def job(self, portal, job_id, **kw):
        data = dict(job_title="Nurse", degree="BSN", specialty="ICU", city="Indore", state="MP",
                    bill_rate=Decimal("50"), status="Open", extra={})
        data.update(kw)
        return Job.objects.create(sheet=self.sheets[portal.pk], portal=portal, job_id=job_id, **data)

    def get(self, **params):
        return self.client.get(reverse("search"), params)

    def ids(self, resp):
        return [j.job_id for j in resp.context["page"]]

    def labels(self, resp):
        return [c["label"] for c in resp.context["columns"]]


class AccessTests(SearchBase):
    def test_login_required(self):
        self.client.logout()
        for url in [reverse("search"), reverse("search_export", args=["csv"]),
                    reverse("search_export", args=["xlsx"])]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn(reverse("login"), r["Location"])

    def test_regular_users_can_search_and_export(self):
        self.job(self.pa, "1")
        self.assertEqual(self.get().status_code, 200)
        self.assertEqual(self.client.get(reverse("search_export", args=["csv"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("search_export", args=["xlsx"])).status_code, 200)

    def test_unknown_export_format_404(self):
        self.assertEqual(self.client.get(reverse("search_export", args=["pdf"])).status_code, 404)

    def test_nav_has_search_link(self):
        self.assertContains(self.get(), reverse("search"))


class FilterTests(SearchBase):
    def test_filter_chips_remove_only_their_own_filter(self):
        self.job(self.pa, "1", city="Indore", status="Open")
        r = self.get(city="Indore", status=["Open", "Closed"], portal=str(self.pa.pk))
        chips = {c["label"]: c["url"] for c in r.context["chips"]}
        self.assertEqual(set(chips), {"City: Indore", "Status: Open", "Status: Closed",
                                      f"Portal: {self.pa.name}"})
        self.assertNotIn("city=", chips["City: Indore"])
        self.assertIn("status=Open", chips["City: Indore"])
        self.assertNotIn("status=Open", chips["Status: Open"])
        self.assertIn("status=Closed", chips["Status: Open"])
        self.assertIn("city=Indore", chips["Status: Open"])

    def test_all_active_portals_shown_and_inactive_hidden(self):
        self.job(self.pa, "1")
        self.job(self.pb, "2")
        self.job(self.pc, "3")
        r = self.get()
        self.assertEqual(sorted(self.ids(r)), ["1", "2"])
        self.assertEqual(r.context["total"], 2)
        self.pc.is_active = True
        self.pc.save()
        self.assertEqual(sorted(self.ids(self.get())), ["1", "2", "3"])

    def test_text_filters_are_case_insensitive_contains(self):
        self.job(self.pa, "1", job_title="Registered Nurse", city="Indore", state="MP",
                 degree="BSN", specialty="ICU")
        self.job(self.pa, "2", job_title="Physiotherapist", city="Bhopal", state="MP",
                 degree="BPT", specialty="Ortho")
        self.job(self.pa, "3", job_title="Nurse Aide", city="Pune", state="MH",
                 degree="Diploma", specialty="ICU")
        self.assertEqual(sorted(self.ids(self.get(job_title="nurse"))), ["1", "3"])
        self.assertEqual(self.ids(self.get(city="BHOP")), ["2"])
        self.assertEqual(sorted(self.ids(self.get(state="mp"))), ["1", "2"])
        self.assertEqual(self.ids(self.get(degree="dipl")), ["3"])
        self.assertEqual(sorted(self.ids(self.get(specialty="icu"))), ["1", "3"])
        self.assertEqual(self.ids(self.get(job_title="nurse", state="MH")), ["3"])  # AND

    def test_job_id_is_exact_not_contains(self):
        for jid in ["123", "1234", "9123"]:
            self.job(self.pa, jid)
        self.assertEqual(self.ids(self.get(job_id="123")), ["123"])
        self.assertEqual(self.ids(self.get(job_id="12")), [])
        self.assertEqual(self.ids(self.get(job_id=" 1234 ")), ["1234"])

    def test_several_job_ids_at_once(self):
        for jid in ["1", "2", "3", "4"]:
            self.job(self.pa, jid)
        r = self.get(job_id="2, 4\n3")
        self.assertEqual(sorted(self.ids(r)), ["2", "3", "4"])

    def test_same_job_id_on_two_portals_returns_both(self):
        self.job(self.pa, "77")
        self.job(self.pb, "77")
        r = self.get(job_id="77")
        self.assertEqual(r.context["total"], 2)

    def test_bill_rate_range(self):
        self.job(self.pa, "1", bill_rate=Decimal("40"))
        self.job(self.pa, "2", bill_rate=Decimal("55.50"))
        self.job(self.pa, "3", bill_rate=Decimal("70"))
        self.job(self.pa, "4", bill_rate=None)
        self.assertEqual(sorted(self.ids(self.get(rate_min="50"))), ["2", "3"])
        self.assertEqual(sorted(self.ids(self.get(rate_max="55.5"))), ["1", "2"])
        self.assertEqual(self.ids(self.get(rate_min="45", rate_max="60")), ["2"])
        self.assertEqual(self.ids(self.get(rate_min="$40", rate_max="40")), ["1"])

    def test_invalid_rate_is_ignored_with_a_message(self):
        self.job(self.pa, "1")
        for bad in ["abc", "-5", "nan"]:
            r = self.get(rate_min=bad)
            self.assertEqual(self.ids(r), ["1"], bad)
            self.assertTrue(r.context["p"].errors, bad)
            self.assertContains(r, "must be a number")

    def test_status_multi_select_is_case_insensitive(self):
        self.job(self.pa, "1", status="Open")
        self.job(self.pa, "2", status="OPEN")
        self.job(self.pa, "3", status="Filled")
        self.job(self.pa, "4", status="On Hold")
        self.assertEqual(sorted(self.ids(self.get(status="open"))), ["1", "2"])
        self.assertEqual(sorted(self.ids(self.get(status=["Open", "Filled"]))), ["1", "2", "3"])

    def test_status_options_are_admin_list_plus_values_in_data(self):
        self.job(self.pa, "1", status="Open")
        self.job(self.pa, "2", status="Urgent")
        self.job(self.pa, "3", status="OPEN")  # same as "Open", no duplicate option
        values = [o["value"] for o in self.get().context["status_options"]]
        self.assertEqual(values[:5], ["Open", "Filled", "On Hold", "Closed", "Pending"])
        self.assertIn("Urgent", values)
        self.assertNotIn("OPEN", values)

    def test_portal_filter(self):
        self.job(self.pa, "1")
        self.job(self.pb, "2")
        self.assertEqual(self.ids(self.get(portal=self.pb.pk)), ["2"])
        self.assertEqual(sorted(self.ids(self.get(portal=[self.pa.pk, self.pb.pk]))), ["1", "2"])
        self.assertEqual(sorted(self.ids(self.get(portal="abc"))), ["1", "2"])  # junk ignored

    def test_filter_values_are_kept_in_the_form(self):
        self.job(self.pa, "1")
        r = self.get(city="Indore", job_id="1", rate_min="10", status="Open", portal=self.pa.pk)
        self.assertContains(r, 'value="Indore"')
        self.assertContains(r, 'name="job_id" value="1"')
        self.assertContains(r, 'name="rate_min" value="10"')
        self.assertContains(r, 'value="Open" checked')

    def test_no_results_message(self):
        self.assertContains(self.get(city="Nowhere"), "No jobs match these filters.")


class DisplayTests(SearchBase):
    def setUp(self):
        super().setUp()
        self.job(self.pa, "1", bill_rate=Decimal("55.00"))
        self.job(self.pa, "2", bill_rate=Decimal("60.50"), city="-", specialty="-")

    def test_default_shows_all_fields(self):
        self.assertEqual(self.labels(self.get()), ALL_LABELS)

    def test_bill_rate_plain_number_and_dash_for_blank(self):
        r = self.get()
        rows = {row[1]: row for row in r.context["rows"]}
        self.assertEqual(rows["1"][7], "55")
        self.assertEqual(rows["2"][7], "60.5")
        self.assertEqual(rows["2"][5], "-")
        self.job(self.pa, "3", bill_rate=None)
        rows = {row[1]: row for row in self.get().context["rows"]}
        self.assertEqual(rows["3"][7], "-")

    def test_field_chooser_shows_only_chosen_in_canonical_order(self):
        r = self.get(fields=["status", "job_id", "city"])
        self.assertEqual(self.labels(r), ["Job ID", "City", "Status"])
        self.assertEqual(r.context["rows"][0], ["1", "Indore", "Open"])

    def test_invalid_field_names_ignored(self):
        r = self.get(fields=["job_id", "password", "extra"])
        self.assertEqual(self.labels(r), ["Job ID"])

    def test_choice_is_remembered_in_session_then_overridden(self):
        self.get(fields=["job_id", "state"])
        self.assertEqual(self.labels(self.get()), ["Job ID", "State"])
        self.assertEqual(self.labels(self.get(fields=["city"])), ["City"])
        self.assertEqual(self.labels(self.get()), ["City"])

    def test_remembered_choice_is_per_session(self):
        self.get(fields=["job_id"])
        other = self.client_class()
        other.login(username="admin@x.com", password="adminpass123")
        r = other.get(reverse("search"))
        self.assertEqual([c["label"] for c in r.context["columns"]], ALL_LABELS)

    def test_admin_default_fields_apply_when_nothing_chosen(self):
        DisplaySetting.objects.update(default_fields=["job_id", "status"])
        self.assertEqual(self.labels(self.get()), ["Job ID", "Status"])

    def test_default_falls_back_to_all_if_setting_missing_or_empty(self):
        DisplaySetting.objects.update(default_fields=[])
        self.assertEqual(self.labels(self.get()), ALL_LABELS)
        DisplaySetting.objects.all().delete()
        self.assertEqual(self.labels(self.get()), ALL_LABELS)


class ExtraColumnTests(SearchBase):
    def setUp(self):
        super().setUp()
        self.job(self.pa, "1", extra={"Work Mode": "Remote"})
        self.job(self.pb, "2", extra={"Shift": "Night"})
        self.job(self.pb, "3", extra={})

    def test_off_by_default(self):
        r = self.get()
        self.assertEqual(self.labels(r), ALL_LABELS)
        self.assertNotContains(r, "Work Mode")
        self.assertNotContains(r, "Night")
        self.assertNotContains(self.get(extra="0"), "Work Mode")

    def test_toggle_checkbox_is_unchecked_by_default(self):
        self.assertNotContains(self.get(), 'name="extra" value="1" checked')
        self.assertContains(self.get(extra="1"), 'name="extra" value="1" checked')

    def test_on_adds_extra_columns_with_dash_for_missing(self):
        r = self.get(extra="1")
        self.assertEqual(self.labels(r), ALL_LABELS + ["Shift", "Work Mode"])
        rows = {row[1]: row for row in r.context["rows"]}
        self.assertEqual(rows["1"][-2:], ["-", "Remote"])
        self.assertEqual(rows["2"][-2:], ["Night", "-"])
        self.assertEqual(rows["3"][-2:], ["-", "-"])

    def test_extra_columns_follow_the_filters(self):
        r = self.get(extra="1", portal=self.pa.pk)
        self.assertEqual(self.labels(r), ALL_LABELS + ["Work Mode"])

    def test_extra_columns_are_not_sortable_links(self):
        cols = self.get(extra="1").context["columns"]
        self.assertTrue(all(c["url"] is None for c in cols[len(ALL_LABELS):]))

    def test_toggle_survives_in_links(self):
        r = self.get(extra="1")
        self.assertIn("extra=1", r.context["base_qs"])


class SortAndPageTests(SearchBase):
    def test_job_id_sorts_numerically(self):
        for jid in ["9", "10", "100", "20"]:
            self.job(self.pa, jid)
        self.assertEqual(self.ids(self.get(sort="job_id")), ["9", "10", "20", "100"])
        self.assertEqual(self.ids(self.get(sort="job_id", dir="desc")), ["100", "20", "10", "9"])

    def test_bill_rate_sort_puts_blank_last_both_ways(self):
        self.job(self.pa, "1", bill_rate=Decimal("30"))
        self.job(self.pa, "2", bill_rate=None)
        self.job(self.pa, "3", bill_rate=Decimal("10"))
        self.assertEqual(self.ids(self.get(sort="bill_rate")), ["3", "1", "2"])
        self.assertEqual(self.ids(self.get(sort="bill_rate", dir="desc")), ["1", "3", "2"])

    def test_text_and_portal_sort(self):
        self.job(self.pa, "1", city="Pune")
        self.job(self.pb, "2", city="Agra")
        self.job(self.pa, "3", city="Delhi")
        self.assertEqual(self.ids(self.get(sort="city")), ["2", "3", "1"])
        self.assertEqual(self.ids(self.get(sort="portal", dir="desc")), ["2", "1", "3"])

    def test_bad_sort_falls_back_to_portal(self):
        self.job(self.pb, "1")
        self.job(self.pa, "2")
        r = self.get(sort="password; drop table", dir="sideways")
        self.assertEqual(self.ids(r), ["2", "1"])

    def test_header_links_toggle_direction(self):
        self.job(self.pa, "1")
        cols = {c["label"]: c for c in self.get(sort="city").context["columns"]}
        self.assertIn("sort=city&dir=desc", cols["City"]["url"])
        self.assertEqual(cols["City"]["arrow"], "▲")
        self.assertIn("sort=state&dir=asc", cols["State"]["url"])
        cols = {c["label"]: c for c in self.get(sort="city", dir="desc").context["columns"]}
        self.assertIn("dir=asc", cols["City"]["url"])
        self.assertEqual(cols["City"]["arrow"], "▼")

    def test_sort_links_keep_filters_and_fields(self):
        self.job(self.pa, "1")
        r = self.get(city="Indore", fields=["job_id", "city"], extra="1")
        url = r.context["columns"][0]["url"]
        for part in ["city=Indore", "fields=job_id", "fields=city", "extra=1"]:
            self.assertIn(part, url)

    def test_pagination(self):
        for i in range(120):
            self.job(self.pa, str(i))
        r = self.get(sort="job_id")
        self.assertEqual((r.context["total"], len(r.context["rows"])), (120, 50))
        self.assertEqual(self.ids(r)[:2], ["0", "1"])
        r3 = self.get(sort="job_id", page=3)
        self.assertEqual(len(r3.context["rows"]), 20)
        self.assertEqual(self.ids(r3)[0], "100")
        self.assertEqual(self.get(page=999).context["page"].number, 3)
        self.assertEqual(self.get(page="x").context["page"].number, 1)
        self.assertContains(self.get(city="Indore"), "Page 1 of 3")


class ExportTests(SearchBase):
    def csv_rows(self, **params):
        r = self.client.get(reverse("search_export", args=["csv"]), params)
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r["Content-Type"])
        self.assertIn("attachment; filename=\"jobs_", r["Content-Disposition"])
        self.assertTrue(r["Content-Disposition"].endswith('.csv"'))
        text = r.content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(text)))

    def xlsx_rows(self, **params):
        r = self.client.get(reverse("search_export", args=["xlsx"]), params)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Disposition"].endswith('.xlsx"'))
        wb = load_workbook(io.BytesIO(r.content))
        return wb.active

    def test_csv_exports_all_filtered_rows_not_just_one_page(self):
        for i in range(120):
            self.job(self.pa, str(i))
        self.job(self.pb, "x1", city="Pune")
        rows = self.csv_rows()
        self.assertEqual(rows[0], ALL_LABELS)
        self.assertEqual(len(rows) - 1, 121)
        self.assertEqual(len(self.csv_rows(city="Pune")) - 1, 1)

    def test_export_uses_chosen_fields_sort_and_filters(self):
        self.job(self.pa, "1", city="Pune", bill_rate=Decimal("30.50"))
        self.job(self.pa, "2", city="Agra", bill_rate=Decimal("20"))
        self.job(self.pb, "3", city="Delhi")
        rows = self.csv_rows(fields=["job_id", "city", "bill_rate"], sort="city",
                             portal=self.pa.pk)
        self.assertEqual(rows, [["Job ID", "City", "Bill rate"], ["2", "Agra", "20"],
                                ["1", "Pune", "30.5"]])

    def test_export_matches_what_search_shows(self):
        self.get(fields=["job_id", "status"])  # remembered choice
        self.job(self.pa, "1")
        rows = self.csv_rows()
        self.assertEqual(rows[0], ["Job ID", "Status"])

    def test_export_includes_extra_columns_only_when_toggled(self):
        self.job(self.pa, "1", extra={"Work Mode": "Remote"})
        self.assertEqual(self.csv_rows()[0], ALL_LABELS)
        rows = self.csv_rows(extra="1")
        self.assertEqual(rows[0], ALL_LABELS + ["Work Mode"])
        self.assertEqual(rows[1][-1], "Remote")

    def test_export_search_page_links_carry_the_current_search(self):
        self.job(self.pa, "1")
        r = self.get(city="Indore", fields=["job_id"], sort="job_id", dir="desc", extra="1")
        for part in ["city=Indore", "fields=job_id", "sort=job_id", "dir=desc", "extra=1"]:
            self.assertIn(part, r.context["base_qs"])
        self.assertContains(r, reverse("search_export", args=["csv"]) + "?")
        self.assertContains(r, reverse("search_export", args=["xlsx"]) + "?")

    def test_csv_blocks_formula_injection_but_keeps_plain_dash(self):
        self.job(self.pa, "1", job_title="=HYPERLINK(\"http://evil\",\"x\")",
                 city="+1+1", state="@SUM(A1)", degree="-2+3", specialty="-")
        row = self.csv_rows()[1]
        self.assertEqual(row[2], "'=HYPERLINK(\"http://evil\",\"x\")")
        self.assertEqual(row[5], "'+1+1")
        self.assertEqual(row[6], "'@SUM(A1)")
        self.assertEqual(row[3], "'-2+3")
        self.assertEqual(row[4], "-")

    def test_csv_utf8_names_survive(self):
        self.job(self.pa, "1", city="इंदौर")
        self.assertEqual(self.csv_rows()[1][5], "इंदौर")

    def test_xlsx_content_headers_and_numeric_rate(self):
        self.job(self.pa, "1", bill_rate=Decimal("55.50"))
        self.job(self.pa, "2", bill_rate=None)
        ws = self.xlsx_rows(sort="job_id")
        values = [[c.value for c in row] for row in ws.iter_rows()]
        self.assertEqual(values[0], ALL_LABELS)
        self.assertEqual(values[1][1], "1")
        self.assertEqual(values[1][7], 55.5)
        self.assertIsInstance(values[1][7], float)
        self.assertEqual(values[2][7], "-")
        self.assertEqual(ws.freeze_panes, "A2")

    def test_xlsx_text_is_never_stored_as_a_formula(self):
        self.job(self.pa, "1", job_title="=1+1", city="@SUM(A1)")
        ws = self.xlsx_rows()
        title = ws.cell(row=2, column=3)
        self.assertEqual(title.value, "=1+1")
        self.assertNotEqual(title.data_type, "f")
        self.assertNotEqual(ws.cell(row=2, column=6).data_type, "f")

    def test_xlsx_extra_columns_and_filters(self):
        self.job(self.pa, "1", extra={"Work Mode": "Remote"}, city="Pune")
        self.job(self.pa, "2", city="Agra")
        ws = self.xlsx_rows(extra="1", city="Pune")
        values = [[c.value for c in row] for row in ws.iter_rows()]
        self.assertEqual(len(values), 2)
        self.assertEqual(values[0][-1], "Work Mode")
        self.assertEqual(values[1][-1], "Remote")

    def test_export_of_empty_result_is_just_headers(self):
        self.assertEqual(self.csv_rows(), [ALL_LABELS])
        ws = self.xlsx_rows()
        self.assertEqual(ws.max_row, 1)

    def test_large_export(self):
        Job.objects.bulk_create(
            Job(sheet=self.sheets[self.pa.pk], portal=self.pa, job_id=str(i), bill_rate=Decimal("50"))
            for i in range(6000)
        )
        self.assertEqual(len(self.csv_rows()) - 1, 6000)
        self.assertEqual(self.xlsx_rows().max_row, 6001)


class DisplaySettingAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@x.com", "adminpass123", name="Asha")
        self.client.login(username="admin@x.com", password="adminpass123")
        self.obj = DisplaySetting.objects.get()

    def test_seeded_with_all_fields(self):
        self.assertEqual(len(self.obj.default_fields), 9)

    def test_admin_can_change_default_fields(self):
        url = f"/admin/jobsearch/displaysetting/{self.obj.pk}/change/"
        r = self.client.post(url, {"default_fields": ["status", "job_id"]})
        self.assertEqual(r.status_code, 302)
        self.obj.refresh_from_db()
        self.assertEqual(self.obj.default_fields, ["job_id", "status"])  # canonical order

    def test_at_least_one_field_required(self):
        url = f"/admin/jobsearch/displaysetting/{self.obj.pk}/change/"
        r = self.client.post(url, {})
        self.assertEqual(r.status_code, 200)
        self.obj.refresh_from_db()
        self.assertEqual(len(self.obj.default_fields), 9)

    def test_cannot_add_second_row_or_delete(self):
        self.assertEqual(self.client.get("/admin/jobsearch/displaysetting/add/").status_code, 403)
        r = self.client.post(f"/admin/jobsearch/displaysetting/{self.obj.pk}/delete/")
        self.assertEqual(r.status_code, 403)
        self.assertTrue(DisplaySetting.objects.exists())

    def test_regular_user_cannot_open_it(self):
        User.objects.create_user("u@x.com", "userpass123", name="Ravi")
        self.client.logout()
        self.client.login(username="u@x.com", password="userpass123")
        r = self.client.get(f"/admin/jobsearch/displaysetting/{self.obj.pk}/change/")
        self.assertEqual(r.status_code, 302)


class StateFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from accounts.models import User
        from portals.models import Portal
        cls.user = User.objects.create_user("s@example.com", "pw-pw-pw-pw-1", name="S")
        cls.portal = Portal.objects.create(name="P", is_active=True)
        from sheets.models import Sheet
        cls.sheet = Sheet.objects.create(portal=cls.portal, uploaded_by=cls.user, original_filename="f.xlsx", job_count=4)
        for i, state in enumerate(["CO", "Colorado", "co", "CA"]):
            Job.objects.create(sheet=cls.sheet, portal=cls.portal, job_id=str(i), state=state)

    def ids(self, **params):
        self.client.force_login(self.user)
        r = self.client.get(reverse("search"), params)
        return sorted(j.job_id for j in r.context["page"])

    def test_abbreviation_name_and_suggestion_text_find_both_spellings(self):
        for text in ("CO", "co", "Colorado", "colorado", "CO - Colorado"):
            self.assertEqual(self.ids(state=text), ["0", "1", "2"], text)

    def test_other_text_still_matches_part_of_the_value(self):
        self.assertEqual(self.ids(state="olo"), ["1"])
        self.assertEqual(self.ids(state="C"), ["0", "1", "2", "3"])

    def test_several_states_at_once(self):
        for value in ("CO, CA", "CO - Colorado, CA - California", "colorado,ca", " CA , Colorado "):
            self.assertEqual(self.ids(state=value), ["0", "1", "2", "3"], value)
        self.assertEqual(self.ids(state=["CA", "CO"]), ["0", "1", "2", "3"])  # repeated field
        self.assertEqual(self.ids(state="CA,CA, California"), ["3"])  # same state, one entry

    def test_several_states_show_one_removable_chip_each(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("search"), {"state": "CO, CA"})
        labels = [c["label"] for c in r.context["chips"]]
        self.assertEqual(labels, ["State: CO - Colorado", "State: CA - California"])
        self.assertEqual(r.context["total"], 4)
        self.assertEqual(r.context["state_tokens"], ["CO - Colorado", "CA - California"])
        # removing one chip keeps the other
        self.assertIn("state=CA+-+California", r.context["chips"][0]["url"])
        self.assertNotIn("Colorado", r.context["chips"][0]["url"])

    def test_page_ships_the_state_list(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("search"))
        self.assertContains(r, "us-states")
        self.assertEqual(len(r.context["states"]), 51)

    def test_spellings_helper(self):
        from .states import spellings
        self.assertEqual(spellings("az - arizona"), ("AZ", "Arizona"))
        self.assertEqual(spellings("New York"), ("NY", "New York"))
        self.assertIsNone(spellings("XX"))
        self.assertIsNone(spellings("AZ - Florida"))

    def test_split_states_helper(self):
        from .states import split_states
        self.assertEqual(split_states("co, Colorado ,TX,,"), ["CO - Colorado", "TX - Texas"])
        self.assertEqual(split_states("Indore"), ["Indore"])
        self.assertEqual(split_states(""), [])
