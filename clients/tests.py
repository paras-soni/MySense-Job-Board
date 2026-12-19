from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from . import views
from .models import ClientAlias, ClientState


class ClientsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("u@x.com", "userpass123", name="Ravi")
        cls.admin = User.objects.create_superuser("a@x.com", "adminpass123", name="Asha")

    def get(self, **params):
        self.client.force_login(self.user)
        return self.client.get(reverse("clients"), params)

    def pairs(self, r):
        return [(x["state"], x["client"]) for x in r.context["result"]["rows"]]

    def test_login_required_and_open_to_users_and_admins(self):
        self.assertEqual(self.client.get(reverse("clients")).status_code, 302)
        self.assertEqual(self.client.get(reverse("clients_rs")).status_code, 302)
        for u in (self.user, self.admin):
            self.client.force_login(u)
            for name in ("clients", "clients_rs"):
                r = self.client.get(reverse(name))
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, 'href="/clients/"')  # sidebar entry, for everyone

    def test_sidebar_entry_sits_right_below_search(self):
        self.client.force_login(self.user)
        html = self.client.get(reverse("clients")).content.decode()
        self.assertLess(html.index('title="Search"'), html.index('title="Clients"'))
        self.assertLess(html.index('title="Clients"'), html.index('title="Log out"'))

    def test_state_search_every_spelling_gives_the_same_result(self):
        base = self.pairs(self.get(by="state", q="CO"))
        self.assertTrue(base)
        for text in ("co", "Colorado", "colorado", "CO - Colorado"):
            self.assertEqual(self.pairs(self.get(by="state", q=text)), base, text)
        self.assertTrue(all(s == "CO - Colorado" for s, _ in base))
        self.assertIn(("CO - Colorado", "Medely"), base)

    def test_state_results_have_no_duplicates(self):
        for code in ("CA", "NH", "OK"):
            found = self.pairs(self.get(by="state", q=code))
            self.assertEqual(len(found), len(set(found)))

    def test_merge_keeps_associations_found_in_only_one_sheet(self):
        # Only in "Gautam": Medely in Colorado. Only in "All Portals": Bude in Georgia, Ascension in Alabama.
        self.assertIn(("GA - Georgia", "Bude"), self.pairs(self.get(by="state", q="GA")))
        self.assertIn(("AL - Alabama", "Ascension"), self.pairs(self.get(by="state", q="AL")))
        self.assertIn(("CO - Colorado", "Medely"), self.pairs(self.get(by="state", q="CO")))

    def test_same_client_written_differently_in_the_two_sheets_is_one_client(self):
        names = {c for _, c in views.load()["main"]}
        for old in ("Medifis", "Swiftwise", "AYA", "TRS - Centrafi", "Vendly - Midwest"):
            self.assertNotIn(old, names)
        self.assertEqual(len([n for n in names if n.casefold() == "aya"]), 1)
        # Medefis is in Alaska in both sheets: one row, not two.
        ak = self.pairs(self.get(by="state", q="AK"))
        self.assertEqual(ak.count(("AK - Alaska", "Medefis")), 1)

    def test_odd_state_spellings_in_the_source_are_normalised(self):
        main = views.load()["main"]
        states = {s for s, _ in main}
        self.assertEqual(len(states), 51)
        self.assertIn(("DC", "Aya"), [tuple(p) for p in main])        # "Washington DC" / "District of Columbia"
        self.assertIn(("PA", "B4Health GHR"), [tuple(p) for p in main])  # "PA- Pennsyvania"
        self.assertIn(("LA", "FlentisPro Ochsner Talentprocure"), [tuple(p) for p in main])  # "LA-Louisiana"

    def test_client_search_lists_every_state_and_accepts_the_other_sheets_spelling(self):
        r = self.get(by="client", q="Aya")
        self.assertEqual({c for _, c in self.pairs(r)}, {"Aya"})
        self.assertGreater(len(self.pairs(r)), 25)
        self.assertEqual(self.pairs(self.get(by="client", q="swiftwise")), self.pairs(self.get(by="client", q="ShiftWise")))
        self.assertEqual(self.pairs(self.get(by="client", q="trio_ahsa")), self.pairs(self.get(by="client", q="Trio AHSA")))

    def test_client_search_has_no_duplicate_states(self):
        found = self.pairs(self.get(by="client", q="Centrafi TRS"))
        self.assertEqual(len(found), len(set(found)))
        self.assertEqual(len([s for s, _ in found]), len({s for s, _ in found}))

    def test_nothing_found_and_empty_search(self):
        self.assertContains(self.get(by="state", q="Atlantis"), "No state matches")
        self.assertContains(self.get(by="client", q="Nope Corp"), "No client matches")
        self.assertContains(self.get(by="state", q=""), "to search")

    def test_unknown_by_falls_back_to_state(self):
        self.assertEqual(self.get(by="x", q="CO").context["by"], "state")

    def test_page_ships_suggestion_lists(self):
        r = self.get()
        self.assertEqual(len(r.context["state_options"]), 51)
        self.assertContains(r, "client-names")

    def test_rightsourcing_shows_everything_at_once_in_the_same_format(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("clients_rs"))
        rows = [(x["state"], x["client"]) for x in r.context["rows"]]
        self.assertEqual(r.context["count"], 23)
        self.assertEqual(len(rows), len(set(rows)))
        self.assertIn(("CA - California", "UCI Health"), rows)
        self.assertIn(("KY - Kentucky", "Norton Healthcare"), rows)  # blank state cell continues the one above
        self.assertContains(r, "UCI Health")
        # RS sheet only: nothing from the main list leaks in
        self.assertNotContains(r, "Medefis")
        self.assertNotContains(r, "Healthtrust")


class ManageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("u@x.com", "userpass123", name="Ravi")
        cls.admin = User.objects.create_superuser("a@x.com", "adminpass123", name="Asha")

    def setUp(self):
        self.client.force_login(self.admin)

    def listed(self, code, roster="main"):
        return sorted(ClientState.objects.filter(roster=roster, state=code).values_list("client", flat=True))

    def test_seeded_from_the_workbook_data(self):
        self.assertEqual(ClientState.objects.filter(roster="main").count(), 310)
        self.assertEqual(ClientState.objects.filter(roster="rs").count(), 23)
        self.assertTrue(ClientAlias.objects.filter(client="ShiftWise", alias="Swiftwise").exists())

    def test_only_admins_can_open_or_change_anything(self):
        pair = ClientState.objects.first()
        urls = [reverse("clients_manage"), reverse("clients_manage_state", args=["CO"]),
                reverse("clients_manage_client") + "?name=Aya"]
        posts = [reverse("clients_manage_add"), reverse("clients_manage_edit", args=[pair.pk]),
                 reverse("clients_manage_delete", args=[pair.pk]), reverse("clients_manage_remove")]
        self.client.logout()
        for u in urls + posts:
            self.assertEqual(self.client.get(u).status_code, 302, u)
        self.client.force_login(self.user)
        for u in urls:
            self.assertEqual(self.client.get(u).status_code, 403, u)
        before = ClientState.objects.count()
        for u in posts:
            self.assertEqual(self.client.post(u, {"client": "Hack", "state": "CO"}).status_code, 403, u)
        self.assertEqual(ClientState.objects.count(), before)

    def test_manage_link_in_sidebar_is_admin_only_and_below_clients(self):
        html = self.client.get(reverse("clients")).content.decode()
        self.assertLess(html.index('title="Clients"'), html.index('title="Manage clients"'))
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse("clients")), "Manage clients")

    def test_pages_render_for_both_lists_and_both_views(self):
        for roster in ("main", "rs"):
            for by in ("state", "client"):
                r = self.client.get(reverse("clients_manage"), {"list": roster, "by": by})
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.context["entries"])
            self.assertEqual(self.client.get(reverse("clients_manage_state", args=["co"]), {"list": roster}).status_code, 200)
        self.assertEqual(self.client.get(reverse("clients_manage_state", args=["ZZ"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("clients_manage_client"), {"name": "No such client"}).status_code, 404)
        r = self.client.get(reverse("clients_manage_client"), {"name": "aya"})
        self.assertEqual(r.context["name"], "Aya")

    def test_add_client_to_state_shows_in_search_straight_away(self):
        r = self.client.post(reverse("clients_manage_add"), {"list": "main", "state": "CO", "client": "  Brand   New  "})
        self.assertRedirects(r, "/clients/manage/state/CO/?list=main", fetch_redirect_response=False)
        self.assertIn("Brand New", self.listed("CO"))
        self.client.force_login(self.user)
        found = self.client.get(reverse("clients"), {"by": "state", "q": "CO"}).context["result"]["rows"]
        self.assertIn({"state": "CO - Colorado", "client": "Brand New"}, found)
        found = self.client.get(reverse("clients"), {"by": "client", "q": "brand new"}).context["result"]["rows"]
        self.assertEqual([x["state"] for x in found], ["CO - Colorado"])

    def test_add_reuses_existing_spelling_and_rejects_duplicates_and_bad_input(self):
        n = ClientState.objects.count()
        self.client.post(reverse("clients_manage_add"), {"list": "main", "state": "CO", "client": "MEDELY"})
        self.assertEqual(ClientState.objects.count(), n)  # already in Colorado
        self.client.post(reverse("clients_manage_add"), {"list": "main", "state": "TX", "client": "medely"})
        self.assertEqual(ClientState.objects.count(), n + 1)
        self.assertIn("Medely", self.listed("TX"))  # kept the spelling already in use
        for bad in ({"state": "", "client": "X"}, {"state": "ZZ", "client": "X"}, {"state": "CO", "client": "  "},
                    {"state": "CO", "client": "x" * 121}):
            self.client.post(reverse("clients_manage_add"), {"list": "main", **bad})
        self.assertEqual(ClientState.objects.count(), n + 1)

    def test_add_new_client_from_the_client_view_opens_its_page(self):
        r = self.client.post(reverse("clients_manage_add"),
                             {"list": "rs", "state": "NY", "client": "Fresh RS", "open": "client"})
        self.assertEqual(r["Location"], "/clients/manage/client/?list=rs&name=Fresh+RS")
        self.assertEqual(self.listed("NY", "rs"), sorted(self.listed("NY", "rs")))
        self.assertIn("Fresh RS", self.listed("NY", "rs"))
        self.assertNotIn("Fresh RS", self.listed("NY", "main"))  # the lists are separate

    def test_remove_client_from_a_state(self):
        pair = ClientState.objects.get(roster="main", state="CO", client="Aya")
        r = self.client.post(reverse("clients_manage_delete", args=[pair.pk]) + "?back=/clients/manage/state/CO/%3Flist%3Dmain")
        self.assertRedirects(r, "/clients/manage/state/CO/?list=main", fetch_redirect_response=False)
        self.assertNotIn("Aya", self.listed("CO"))
        self.assertTrue(ClientState.objects.filter(roster="main", client="Aya").exists())  # other states untouched

    def test_removing_a_clients_only_state_from_the_state_page_stays_on_that_page(self):
        pair = ClientState.objects.get(roster="main", state="CO", client="Medely")
        r = self.client.post(reverse("clients_manage_delete", args=[pair.pk]) + "?back=/clients/manage/state/CO/%3Flist%3Dmain")
        self.assertRedirects(r, "/clients/manage/state/CO/?list=main", fetch_redirect_response=False)
        self.assertFalse(ClientState.objects.filter(roster="main", client="Medely").exists())

    def test_removing_the_last_state_of_a_client_returns_to_the_list_and_drops_its_spellings(self):
        ClientState.objects.filter(roster="main", client="ShiftWise").exclude(state="AZ").delete()
        pair = ClientState.objects.get(roster="main", client="ShiftWise")
        r = self.client.post(reverse("clients_manage_delete", args=[pair.pk]) + "?back=/clients/manage/client/%3Fname%3DShiftWise")
        self.assertRedirects(r, "/clients/manage/?list=main&by=client", fetch_redirect_response=False)
        self.assertFalse(ClientAlias.objects.filter(client="ShiftWise").exists())

    def test_remove_client_from_every_state(self):
        r = self.client.post(reverse("clients_manage_remove") + "?list=main&name=Aya&back=/clients/manage/%3Flist%3Dmain%26by%3Dclient")
        self.assertEqual(r.status_code, 302)
        self.assertFalse(ClientState.objects.filter(roster="main", key="aya").exists())

    def test_rename_changes_every_state_the_alias_and_search(self):
        pair = ClientState.objects.get(roster="main", state="AZ", client="ShiftWise")
        states = ClientState.objects.filter(roster="main", client="ShiftWise").count()
        self.assertGreater(states, 1)
        self.client.post(reverse("clients_manage_edit", args=[pair.pk]), {"client": "ShiftWise Pro"})
        self.assertFalse(ClientState.objects.filter(roster="main", client="ShiftWise").exists())
        self.assertEqual(ClientState.objects.filter(roster="main", client="ShiftWise Pro").count(), states)
        self.assertTrue(ClientAlias.objects.filter(client="ShiftWise Pro", alias="Swiftwise").exists())
        found = self.client.get(reverse("clients"), {"by": "client", "q": "swiftwise"}).context["result"]
        self.assertEqual(found["count"], states)

    def test_rename_from_the_client_page_opens_the_new_name_and_blocks_clashes(self):
        pair = ClientState.objects.filter(roster="main", client="Medely").first()
        r = self.client.post(reverse("clients_manage_edit", args=[pair.pk]), {"client": "Medely Plus", "open": "client"})
        self.assertEqual(r["Location"], "/clients/manage/client/?list=main&name=Medely+Plus")
        pair.refresh_from_db()
        clash = self.client.post(reverse("clients_manage_edit", args=[pair.pk]), {"client": "aya"})
        self.assertEqual(clash.status_code, 302)
        pair.refresh_from_db()
        self.assertEqual(pair.client, "Medely Plus")  # unchanged: Aya exists
        self.client.post(reverse("clients_manage_edit", args=[pair.pk]), {"client": "MEDELY plus"})  # only the case
        pair.refresh_from_db()
        self.assertEqual(pair.client, "MEDELY plus")

    def test_move_a_client_to_another_state_and_block_duplicates(self):
        pair = ClientState.objects.get(roster="main", state="CO", client="Medely")
        self.client.post(reverse("clients_manage_edit", args=[pair.pk]), {"state": "TX"})
        pair.refresh_from_db()
        self.assertEqual(pair.state, "TX")
        other = ClientState.objects.filter(roster="main", client="Aya").exclude(state="AK").first()
        aya_ak = ClientState.objects.get(roster="main", client="Aya", state="AK")
        self.client.post(reverse("clients_manage_edit", args=[aya_ak.pk]), {"state": other.state})
        aya_ak.refresh_from_db()
        self.assertEqual(aya_ak.state, "AK")  # already listed there
        self.client.post(reverse("clients_manage_edit", args=[aya_ak.pk]), {"state": "ZZ"})
        aya_ak.refresh_from_db()
        self.assertEqual(aya_ak.state, "AK")

    def test_rightsourcing_list_is_editable_and_shown_on_its_page(self):
        pair = ClientState.objects.filter(roster="rs").first()
        name = pair.client
        self.client.post(reverse("clients_manage_edit", args=[pair.pk]), {"client": "RS Renamed"})
        r = self.client.get(reverse("clients_rs"))
        self.assertContains(r, "RS Renamed")
        self.assertNotContains(r, f"<td>{name}</td>")
        self.client.post(reverse("clients_manage_add"), {"list": "rs", "state": "WY", "client": "Only RS"})
        self.assertContains(self.client.get(reverse("clients_rs")), "<td>Only RS</td>")
        self.assertNotContains(self.client.get(reverse("clients"), {"by": "client", "q": "Only RS"}), "<td>WY - Wyoming</td>")
        self.client.post(reverse("clients_manage_delete", args=[ClientState.objects.get(roster="rs", client="Only RS").pk]))
        self.assertNotContains(self.client.get(reverse("clients_rs")), "<td>Only RS</td>")

    def test_changes_need_post_and_unsafe_return_links_are_ignored(self):
        pair = ClientState.objects.first()
        for name in ("clients_manage_add", "clients_manage_remove"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 405)
        for name in ("clients_manage_edit", "clients_manage_delete"):
            self.assertEqual(self.client.get(reverse(name, args=[pair.pk])).status_code, 405)
        r = self.client.post(reverse("clients_manage_add"),
                             {"list": "main", "state": "CO", "client": "Zed", "next": "https://evil.example/"})
        self.assertEqual(r["Location"], "/clients/manage/state/CO/?list=main")
