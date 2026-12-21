import datetime
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import User
from . import client

NYC_MONTHS = {10: 358, 11: 358, 12: 358, 1: 189, 2: 189, 3: 296, 4: 296, 5: 296, 6: 296,
              7: 250, 8: 250, 9: 358}


def api_answer(city="New York City", mie=92, zip_code="", months=NYC_MONTHS, count=1):
    """The shape GSA's v2 API answers with."""
    rate = {"meals": mie, "zip": zip_code, "city": city, "county": "Bronx / Kings / New York / Queens / Richmond",
            "months": {"month": [{"number": n, "short": "x", "long": "x", "value": v}
                                 for n, v in months.items()]}}
    return {"rates": [{"state": "NY", "year": "2027", "rate": [rate] * count}]}


class FiscalYearTests(SimpleTestCase):
    def test_default_fiscal_year(self):
        self.assertEqual(client.default_fiscal_year(datetime.date(2026, 12, 20)), 2027)
        self.assertEqual(client.default_fiscal_year(datetime.date(2026, 9, 30)), 2026)
        self.assertEqual(client.default_fiscal_year(datetime.date(2027, 1, 5)), 2027)

    def test_calendar_year_of_month(self):
        self.assertEqual(client.calendar_year(2027, 12), 2026)
        self.assertEqual(client.calendar_year(2027, 1), 2027)

    def test_urls(self):
        self.assertEqual(client.city_url("New York City", "NY", 2027),
                         "https://api.gsa.gov/travel/perdiem/v2/rates/city/New%20York%20City/state/NY/year/2027")
        self.assertEqual(client.zip_url("10001", 2027),
                         "https://api.gsa.gov/travel/perdiem/v2/rates/zip/10001/year/2027")

    def test_parse_and_build_match_the_gsa_site(self):
        dest = client.parse(api_answer())[0]
        r = client.build(dest, 2027, 12, 7)
        self.assertEqual((r["lodging"], r["mie"], r["daily"], r["total"]), ("$358", "$92", "$450", "$3,150"))
        self.assertEqual(client.build(dest, 2027, 1, 7)["total"], "$1,967")  # (189 + 92) * 7
        self.assertEqual(r["grid"][0]["name"], "Oct")
        self.assertEqual([m["now"] for m in r["grid"]].index(True), 2)

    def test_parse_tolerates_single_objects_and_strings(self):
        data = {"rates": [{"state": "TX", "rate": {"meals": "$74", "city": "Austin", "county": "Travis",
                "months": {"month": {"number": "12", "value": "199.50"}}}}]}
        d = client.parse(data)[0]
        self.assertEqual((d["mie"], d["months"]), (74, {12: 199.5}))
        self.assertEqual(client.build(d, 2027, 12, 2)["total"], "$547")

    def test_city_names_are_cleaned_the_way_gsa_wants(self):
        self.assertEqual(client.city_url("O'Fallon", "MO", 2027).split("/city/")[1].split("/")[0], "O%20Fallon")
        self.assertEqual(client.city_url("East St. Louis", "IL", 2027).split("/city/")[1].split("/")[0], "East%20St%20Louis")
        self.assertEqual(client.city_url("Wilkes-Barre", "PA", 2027).split("/city/")[1].split("/")[0], "Wilkes%20Barre")

    def test_parse_empty(self):
        self.assertEqual(client.parse({"rates": []}), [])
        self.assertEqual(client.parse({}), [])


class GsaViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("u@x.com", "userpass123", name="Ravi")
        cls.admin = User.objects.create_superuser("a@x.com", "adminpass123", name="Asha")

    def setUp(self):
        cache.clear()
        self.today = mock.patch("gsa.views.timezone.localdate", return_value=datetime.date(2026, 12, 20))
        self.today.start()
        self.addCleanup(self.today.stop)

    def get(self, **params):
        self.client.force_login(self.user)
        params.setdefault("go", "1")
        params.pop("days", None)
        return self.client.get(reverse("gsa"), params)

    def test_login_required(self):
        self.assertEqual(self.client.get(reverse("gsa")).status_code, 302)

    def test_admin_does_not_get_the_page_or_the_sidebar_entry(self):
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(reverse("gsa")), reverse("home"))
        self.assertNotContains(self.client.get(reverse("home")), 'title="GSA"')

    def test_sidebar_entry_for_users(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("home")), 'title="GSA"')

    def test_form_defaults_to_fy2027_current_month_and_7_days(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("gsa"))
        self.assertEqual((r.context["fy"], r.context["month"], r.context["days"]), ("2027", "12", 7))
        self.assertIsNone(r.context["results"])

    @mock.patch("gsa.client.fetch")
    def test_state_and_city_search(self, fetch):
        fetch.return_value = api_answer()
        r = self.get(mode="city", state="NY", city="New York City", fy="2027", month="12")
        fetch.assert_called_once_with(client.city_url("New York City", "NY", 2027))
        self.assertEqual(r.context["results"][0]["total"], "$3,150")
        self.assertContains(r, "$3,150")

    @mock.patch("gsa.client.fetch")
    def test_zip_search_and_other_month(self, fetch):
        fetch.return_value = api_answer(zip_code="10001")
        r = self.get(mode="zip", zip="10001", fy="2027", month="1")
        fetch.assert_called_once_with(client.zip_url("10001", 2027))
        self.assertEqual(r.context["results"][0]["total"], "$1,967")

    @mock.patch("gsa.client.fetch")
    def test_state_and_city_are_both_required(self, fetch):
        self.assertContains(self.get(mode="city", state="NY", city="", fy="2027", month="12"), "both required")
        self.assertContains(self.get(mode="city", state="", city="Austin", fy="2027", month="12"), "Choose a state")
        fetch.assert_not_called()

    @mock.patch("gsa.client.fetch")
    def test_bad_zip_and_bad_numbers_never_reach_the_api(self, fetch):
        self.assertContains(self.get(mode="zip", zip="1000", fy="2027", month="12"), "5-digit ZIP")
        self.assertContains(self.get(mode="zip", zip="10001", fy="abc", month="12"), "Check the fiscal year")
        self.assertContains(self.get(mode="zip", zip="10001", fy="2027", month="13"), "Check the fiscal year")
        fetch.assert_not_called()

    def test_tabs_are_plain_links_and_zip_tab_shows_only_the_zip_box(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("gsa"), {"mode": "zip"})
        self.assertContains(r, 'href="?mode=zip"')
        self.assertContains(r, 'name="zip"')
        self.assertNotContains(r, 'name="city"')
        self.assertNotContains(r, 'name="days"')
        self.assertIsNone(r.context["results"])
        self.assertIsNone(r.context["error"])

    @mock.patch("gsa.client.fetch")
    def test_every_rate_returned_is_shown(self, fetch):
        fetch.return_value = api_answer(count=2)
        r = self.get(mode="city", state="NY", city="New York City", fy="2027", month="12")
        self.assertEqual(len(r.context["results"]), 2)

    @mock.patch("gsa.client.fetch")
    def test_city_text_cannot_inject_into_the_url(self, fetch):
        r = self.get(mode="city", state="NY", city="../zip/10001", fy="2027", month="12")
        self.assertContains(r, "both required")
        fetch.assert_not_called()

    @mock.patch("gsa.client.fetch")
    def test_nothing_found_and_api_errors_are_shown(self, fetch):
        fetch.return_value = {"rates": []}
        self.assertContains(self.get(mode="zip", zip="99999", fy="2027", month="12"), "No rates found")
        fetch.side_effect = client.GsaError("Could not reach the GSA service.")
        self.assertContains(self.get(mode="zip", zip="10001", fy="2027", month="12"), "Could not reach")

    @mock.patch("gsa.client.urllib.request.urlopen")
    def test_fetch_sends_key_and_caches(self, urlopen):
        import io, json
        urlopen.return_value.__enter__.return_value = io.BytesIO(json.dumps(api_answer()).encode())
        url = client.zip_url("10001", 2027)
        client.fetch(url)
        client.fetch(url)
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(urlopen.call_args[0][0].get_header("X-api-key"), "DEMO_KEY")

    @mock.patch("gsa.client.urllib.request.urlopen")
    def test_http_errors_become_messages(self, urlopen):
        import urllib.error
        for code, text in ((429, "rate limit"), (403, "API key"), (404, "No rates")):
            urlopen.side_effect = urllib.error.HTTPError("u", code, "m", {}, None)
            with self.assertRaisesMessage(client.GsaError, text):
                client.fetch(client.zip_url("10001", 2027 + code))

    @mock.patch("gsa.client.urllib.request.urlopen")
    def test_connection_problems_show_the_real_cause(self, urlopen):
        import urllib.error
        urlopen.side_effect = urllib.error.URLError(OSError("[WinError 10060] timed out"))
        with self.assertRaisesMessage(client.GsaError, "WinError 10060"):
            client.fetch(client.zip_url("10001", 2001))

    @mock.patch("gsa.client._certifi_context", return_value="ctx")
    @mock.patch("gsa.client.urllib.request.urlopen")
    def test_certificate_failure_is_retried_with_certifi(self, urlopen, _ctx):
        import io, json, ssl, urllib.error
        good = mock.MagicMock()
        good.__enter__.return_value = io.BytesIO(json.dumps(api_answer()).encode())
        urlopen.side_effect = [urllib.error.URLError(ssl.SSLCertVerificationError("bad cert")), good]
        self.assertTrue(client.fetch(client.zip_url("10001", 2002)))
        self.assertEqual(urlopen.call_count, 2)
