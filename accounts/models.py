from datetime import timedelta

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone


class Role(models.TextChoices):
    ADMIN = "admin", "Admin"
    USER = "user", "User"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, email, password, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("role", Role.USER)
        return self._create(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra["role"] = Role.ADMIN
        extra.setdefault("name", "Admin")
        return self._create(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.USER)
    is_active = models.BooleanField(default=True)
    # One device at a time: the latest login's token. A session with any other token is
    # signed out. Empty when nobody is signed in.
    device_token = models.CharField(max_length=64, blank=True, editable=False)
    device_ip = models.CharField(max_length=45, blank=True, editable=False)
    # When that login happened and when the signed-in device was last active; both empty
    # when nobody is signed in. Together with the idle limit they tell who is online now.
    signed_in_at = models.DateTimeField(null=True, blank=True, editable=False)
    last_seen = models.DateTimeField(null=True, blank=True, editable=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    objects = UserManager()

    class Meta:
        ordering = ["name"]

    @classmethod
    def online(cls):
        """Active users with a live session: signed in, not idle for SESSION_IDLE_SECONDS and
        not past SESSION_MAX_SECONDS. A session that simply timed out stays listed in the
        database until the person's next visit, so the times are checked here."""
        now = timezone.now()
        return (cls.objects.filter(is_active=True, last_seen__gte=now - timedelta(seconds=settings.SESSION_IDLE_SECONDS),
                                   signed_in_at__gte=now - timedelta(seconds=settings.SESSION_MAX_SECONDS))
                .exclude(device_token="").order_by("-last_seen"))

    @property
    def is_admin(self):
        return self.role == Role.ADMIN

    @property
    def is_staff(self):
        # Only admins may open the Django admin area.
        return self.is_active and self.is_admin

    def save(self, *args, **kwargs):
        self.email = (self.email or "").lower()
        super().save(*args, **kwargs)
        # Admins get full model permissions so they can manage everything.
        # PermissionsMixin.is_superuser is a real field; keep it in sync with role.
        if self.is_superuser != self.is_admin:
            type(self).objects.filter(pk=self.pk).update(is_superuser=self.is_admin)
            self.is_superuser = self.is_admin

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name

    def __str__(self):
        return f"{self.name} <{self.email}>"


class LoginThrottle(models.Model):
    """Failed-login counter. One row per (email, network address); email "" counts
    every failure from that address."""

    email = models.CharField(max_length=254, blank=True)
    ip = models.CharField(max_length=45, blank=True)
    failures = models.PositiveIntegerField(default=0)
    last_failure_at = models.DateTimeField(null=True)
    locked_until = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["email", "ip"], name="uniq_throttle_email_ip"),
        ]


class LoginOutcome(models.TextChoices):
    SUCCESS = "success", "Signed in"
    FAILED = "failed", "Wrong username or password"
    BLOCKED = "blocked", "Blocked (locked out)"
    SIGNED_OUT = "signed_out", "Signed Out"


class LoginEvent(models.Model):
    email = models.CharField(max_length=254)  # as typed; may not belong to any user
    ip = models.CharField(max_length=45, blank=True)
    outcome = models.CharField(max_length=10, choices=LoginOutcome.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
