from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from .models import Portal, PortalMapping, Status, normalize_header


class PortalTests(TestCase):
    def test_statuses_seeded(self):
        self.assertEqual(
            list(Status.objects.values_list("value", flat=True)),
            ["Open", "Filled", "On Hold", "Closed", "Pending"],
        )

    def test_normalize_header(self):
        self.assertEqual(normalize_header("  Bill   RATE "), "bill rate")

    def test_mapping_uniqueness(self):
        p = Portal.objects.create(name="Portal A")
        PortalMapping.objects.create(portal=p, source_header="Req ID", standard_field="job_id")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PortalMapping.objects.create(portal=p, source_header="Other", standard_field="job_id")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PortalMapping.objects.create(portal=p, source_header="req id", standard_field="city")

    def test_same_header_allowed_on_different_portals(self):
        a, b = Portal.objects.create(name="A"), Portal.objects.create(name="B")
        PortalMapping.objects.create(portal=a, source_header="ID", standard_field="job_id")
        PortalMapping.objects.create(portal=b, source_header="ID", standard_field="job_id")

    def test_admin_cannot_leave_portal_active_without_job_id(self):
        User.objects.create_superuser("a@x.com", "adminpass123", name="A")
        self.client.login(username="a@x.com", password="adminpass123")
        data = {
            "name": "P1", "is_active": "on",
            "mappings-TOTAL_FORMS": "1", "mappings-INITIAL_FORMS": "0",
            "mappings-MIN_NUM_FORMS": "0", "mappings-MAX_NUM_FORMS": "1000",
            "mappings-0-source_header": "City", "mappings-0-standard_field": "city",
        }
        self.client.post("/admin/portals/portal/add/", data)
        self.assertFalse(Portal.objects.get(name="P1").is_active)

    def test_admin_can_activate_with_job_id(self):
        User.objects.create_superuser("a@x.com", "adminpass123", name="A")
        self.client.login(username="a@x.com", password="adminpass123")
        data = {
            "name": "P2", "is_active": "on",
            "mappings-TOTAL_FORMS": "1", "mappings-INITIAL_FORMS": "0",
            "mappings-MIN_NUM_FORMS": "0", "mappings-MAX_NUM_FORMS": "1000",
            "mappings-0-source_header": "Req ID", "mappings-0-standard_field": "job_id",
        }
        self.client.post("/admin/portals/portal/add/", data)
        self.assertTrue(Portal.objects.get(name="P2").is_active)
