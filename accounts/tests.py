from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import LoginEvent, LoginThrottle, Role, User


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


class LoginSecurityTests(TestCase):
    PASSWORD = "Correct-Horse-77"

    def setUp(self):
        self.admin = User.objects.create_superuser("boss@example.com", self.PASSWORD, name="Boss")
        self.user = User.objects.create_user("u@example.com", self.PASSWORD, name="Uma")

    def attempt(self, password="nope", email="u@example.com", **extra):
        return self.client.post(reverse("login"), {"username": email, "password": password}, **extra)

    def signed_in(self):
        return "_auth_user_id" in self.client.session

    def test_counts_down_then_locks_even_with_the_right_password(self):
        for left in ("4 attempts", "3 attempts", "2 attempts", "1 attempt "):
            r = self.attempt()
            self.assertContains(r, "Either username or password is wrong.")
            self.assertContains(r, left)
        self.assertContains(self.attempt(), "No attempts left. Try again in 15 minutes.")
        r = self.attempt(self.PASSWORD)
        self.assertContains(r, "Too many wrong attempts")
        self.assertFalse(self.signed_in())

    def test_unknown_and_inactive_accounts_look_the_same(self):
        self.assertContains(self.attempt(email="ghost@example.com"),
                            "Either username or password is wrong. 4 attempts left.")
        self.user.is_active = False
        self.user.save()
        self.assertContains(self.attempt(self.PASSWORD),
                            "Either username or password is wrong. 4 attempts left.")

    def test_email_case_cannot_dodge_the_lock(self):
        for email in ("u@example.com", "U@example.com", " u@EXAMPLE.com ") * 2:
            self.attempt(email=email)
        self.assertContains(self.attempt(self.PASSWORD), "Too many wrong attempts")

    def test_success_resets_the_count(self):
        for _ in range(4):
            self.attempt()
        self.assertEqual(self.attempt(self.PASSWORD).status_code, 302)
        self.client.post(reverse("logout"))
        self.assertContains(self.attempt(), "4 attempts left")

    def test_lock_expires(self):
        for _ in range(5):
            self.attempt()
        LoginThrottle.objects.update(
            locked_until=timezone.now() - timedelta(seconds=1),
            last_failure_at=timezone.now() - timedelta(minutes=16))
        self.assertEqual(self.attempt(self.PASSWORD).status_code, 302)

    def test_many_emails_from_one_address_are_blocked(self):
        for i in range(20):
            self.attempt(email=f"x{i}@example.com")
        self.assertContains(self.attempt(self.PASSWORD), "Too many wrong attempts")
        self.assertEqual(
            self.attempt(self.PASSWORD, REMOTE_ADDR="10.0.0.9").status_code, 302)

    def test_forwarded_address_ignored_unless_trusted(self):
        for i in range(5):
            self.attempt(HTTP_X_REAL_IP=f"10.1.1.{i}")
        self.assertContains(self.attempt(HTTP_X_REAL_IP="10.1.1.99"), "Too many wrong attempts")
        with self.settings(TRUST_X_REAL_IP=True):
            self.assertContains(self.attempt(HTTP_X_REAL_IP="10.1.1.99"), "4 attempts left")

    def test_password_reset_lifts_the_lock_and_enforces_rules(self):
        for _ in range(5):
            self.attempt()
        self.client.force_login(self.admin)
        url = reverse("m_user_edit", args=[self.user.pk])
        weak = {"action": "password", "new_password1": "short1pass", "new_password2": "short1pass"}
        self.assertContains(self.client.post(url, weak), "at least 12 characters")
        good = {"action": "password", "new_password1": "Another-Pass-88",
                "new_password2": "Another-Pass-88"}
        self.assertEqual(self.client.post(url, good).status_code, 302)
        self.client.logout()
        self.assertEqual(self.attempt("Another-Pass-88").status_code, 302)

    def test_history_is_admin_only_and_never_stores_passwords(self):
        self.attempt("Secret-Typed-1")
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("m_logins")).status_code, 403)
        self.client.force_login(self.admin)
        r = self.client.get(reverse("m_logins"))
        self.assertContains(r, "u@example.com")
        self.assertNotContains(r, "Secret-Typed-1")

    def _age(self, seen=0, started=0):
        s = self.client.session
        s["session_seen"] -= seen
        s["session_started"] -= started
        s.save()

    def test_idle_timeout(self):
        self.client.force_login(self.user)
        self._age(seen=2 * 3600 - 60)
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self._age(seen=2 * 3600 + 1)
        r = self.client.get(reverse("home"))
        self.assertIn(reverse("login"), r["Location"])
        self.assertFalse(self.signed_in())

    def test_session_check_is_not_activity(self):
        self.client.force_login(self.user)
        self._age(seen=3600)
        before = self.client.session["session_seen"]
        self.assertEqual(self.client.get(reverse("session_check")).status_code, 204)
        self.assertEqual(self.client.session["session_seen"], before)
        self._age(seen=3601)
        self.assertEqual(self.client.get(reverse("session_check")).status_code, 401)

    def test_login_on_a_second_device_signs_out_the_first(self):
        first, second = self.client_class(), self.client_class()
        for c in (first, second):
            c.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        self.assertEqual(second.get(reverse("home")).status_code, 200)
        r = first.get(reverse("home"))
        self.assertIn(reverse("login"), r["Location"])
        self.assertContains(first.get(reverse("login")), "used on another device")
        self.assertEqual(first.get(reverse("session_check")).status_code, 401)
        self.assertEqual(second.get(reverse("session_check")).status_code, 204)
        self.assertEqual(LoginEvent.objects.filter(outcome="signed_out").count(), 1)
        self.assertEqual(LoginEvent.objects.filter(outcome="success").count(), 2)

    def test_logout_is_recorded_once_and_frees_the_slot(self):
        first = self.client_class()
        first.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        first.post(reverse("logout"))
        self.assertEqual(LoginEvent.objects.filter(outcome="signed_out").count(), 1)
        self.user.refresh_from_db()
        self.assertEqual(self.user.device_token, "")
        # a new login after a clean logout does not log a second sign-out
        first.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        self.assertEqual(LoginEvent.objects.filter(outcome="signed_out").count(), 1)

    def test_replaced_device_logging_out_changes_nothing(self):
        first, second = self.client_class(), self.client_class()
        for c in (first, second):
            c.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        first.post(reverse("logout"))
        self.assertEqual(second.get(reverse("home")).status_code, 200)
        self.assertEqual(LoginEvent.objects.filter(outcome="signed_out").count(), 1)

    def test_idle_timeout_is_recorded_as_signed_out(self):
        self.client.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        self._age(seen=2 * 3600 + 1)
        self.client.get(reverse("home"))
        self.assertEqual(LoginEvent.objects.filter(outcome="signed_out").count(), 1)

    def test_own_password_reset_keeps_the_session(self):
        self.client.post(reverse("login"), {"username": "boss@example.com", "password": self.PASSWORD})
        url = reverse("m_user_edit", args=[self.admin.pk])
        self.client.post(url, {"action": "password", "new_password1": "Another-Pass-88",
                               "new_password2": "Another-Pass-88"})
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)

    def test_history_keeps_only_the_latest_1000(self):
        from . import security
        for i in range(1005):
            security.record(f"a{i}@example.com", "", "failed")
        self.assertEqual(LoginEvent.objects.count(), 1000)
        self.assertTrue(LoginEvent.objects.filter(email="a1004@example.com").exists())
        self.assertFalse(LoginEvent.objects.filter(email="a4@example.com").exists())

    def test_maximum_session_length(self):
        self.client.force_login(self.user)
        self._age(started=12 * 3600 + 1)
        self.assertEqual(self.client.get(reverse("home")).status_code, 302)

    def test_login_history_lists_who_is_logged_in_now(self):
        admin, user = self.client_class(), self.client_class()
        admin.post(reverse("login"), {"username": "boss@example.com", "password": self.PASSWORD})
        r = admin.get(reverse("m_logins"))
        self.assertEqual([u.email for u in r.context["online"]], ["boss@example.com"])
        user.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        r = admin.get(reverse("m_logins"))
        self.assertEqual({u.email for u in r.context["online"]}, {"boss@example.com", "u@example.com"})
        self.assertContains(r, "Currently logged in")
        user.post(reverse("logout"))  # logging out removes the person at once
        r = admin.get(reverse("m_logins"))
        self.assertEqual([u.email for u in r.context["online"]], ["boss@example.com"])

    def test_idle_user_drops_off_the_logged_in_list_before_visiting_again(self):
        from datetime import timedelta
        from django.utils import timezone
        self.client.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        self.assertEqual(list(User.online()), [User.objects.get(email="u@example.com")])
        User.objects.filter(email="u@example.com").update(last_seen=timezone.now() - timedelta(hours=2, seconds=5))
        self.assertEqual(list(User.online()), [])
        User.objects.filter(email="u@example.com").update(last_seen=timezone.now(),
                                                          signed_in_at=timezone.now() - timedelta(hours=12, seconds=5))
        self.assertEqual(list(User.online()), [])

    def test_deactivated_user_is_not_listed_and_activity_refreshes_last_seen(self):
        from datetime import timedelta
        from django.utils import timezone
        self.client.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        old = timezone.now() - timedelta(minutes=30)
        User.objects.filter(email="u@example.com").update(last_seen=old)
        self._age(seen=61)
        self.client.get(reverse("home"))
        self.assertGreater(User.objects.get(email="u@example.com").last_seen, old)
        User.objects.filter(email="u@example.com").update(is_active=False)
        self.assertEqual(list(User.online()), [])

    def test_logged_in_list_is_admin_only_and_second_device_does_not_list_twice(self):
        first, second = self.client_class(), self.client_class()
        for c in (first, second):
            c.post(reverse("login"), {"username": "u@example.com", "password": self.PASSWORD})
        self.assertEqual(User.online().filter(email="u@example.com").count(), 1)
        self.assertEqual(second.get(reverse("m_logins")).status_code, 403)

    def test_security_headers(self):
        r = self.client.get(reverse("login"))
        self.assertIn("script-src 'self'", r["Content-Security-Policy"])
        self.assertEqual(r["Cache-Control"].count("no-store"), 1)

    def test_django_admin_has_no_second_login(self):
        r = self.client.post("/admin/login/?next=/admin/",
                             {"username": "boss@example.com", "password": self.PASSWORD})
        self.assertTrue(r["Location"].startswith(reverse("login")))
        self.assertFalse(self.signed_in())
