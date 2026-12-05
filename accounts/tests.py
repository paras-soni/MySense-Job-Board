from django.test import TestCase
from django.urls import reverse

from .models import Role, User


class AccountTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("Admin@Example.com", "adminpass123", name="Ad")
        self.user = User.objects.create_user("u@example.com", "userpass123", name="Uma")

    def test_email_normalised_and_roles(self):
        self.assertEqual(self.admin.email, "admin@example.com")
        self.assertTrue(self.admin.is_admin and self.admin.is_staff and self.admin.is_superuser)
        self.assertEqual(self.user.role, Role.USER)
        self.assertFalse(self.user.is_staff or self.user.is_superuser)

    def test_role_change_syncs_permissions(self):
        self.user.role = Role.ADMIN
        self.user.save()
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_superuser and self.user.is_staff)

    def test_home_requires_login(self):
        r = self.client.get(reverse("home"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])

    def test_login_logout(self):
        self.assertTrue(self.client.login(username="u@example.com", password="userpass123"))
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("home")).status_code, 302)

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save()
        self.assertFalse(self.client.login(username="u@example.com", password="userpass123"))

    def test_regular_user_blocked_from_admin(self):
        self.client.login(username="u@example.com", password="userpass123")
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 302)

    def test_admin_can_open_admin_and_reset_password(self):
        self.client.login(username="admin@example.com", password="adminpass123")
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        r = self.client.post(
            f"/admin/accounts/user/{self.user.pk}/password/",
            {"password1": "brandNewPass99", "password2": "brandNewPass99"},
        )
        self.assertEqual(r.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("brandNewPass99"))

    def test_admin_can_create_user(self):
        self.client.login(username="admin@example.com", password="adminpass123")
        r = self.client.post(
            "/admin/accounts/user/add/",
            {"name": "New", "email": "new@example.com", "role": "user",
             "password1": "strongpass123", "password2": "strongpass123"},
        )
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(email="new@example.com").exists())
