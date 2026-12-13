from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models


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

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    objects = UserManager()

    class Meta:
        ordering = ["name"]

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
