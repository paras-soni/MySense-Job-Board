from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from . import views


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
