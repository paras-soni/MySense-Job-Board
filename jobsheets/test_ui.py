from django.test import SimpleTestCase

from jobsheets.ui import status_pill


class StatusPillTests(SimpleTestCase):
    def test_known_unknown_and_blank(self):
        self.assertEqual(status_pill(" Open "), "ok")
        self.assertEqual(status_pill("On Hold"), "warn")
        self.assertEqual(status_pill("Something new"), "")
        self.assertIsNone(status_pill("-"))
        self.assertIsNone(status_pill(""))
