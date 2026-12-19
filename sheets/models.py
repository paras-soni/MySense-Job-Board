from django.conf import settings
from django.db import models

from portals.models import Portal


class Sheet(models.Model):
    """The one current sheet of a portal. Replacing or deleting it hard-deletes its jobs."""

    portal = models.OneToOneField(Portal, on_delete=models.CASCADE, related_name="sheet")
    # SET_NULL so an admin can delete a user; the name is kept for display.
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+",
    )
    uploaded_by_name = models.CharField(max_length=150, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    # Uploader's role at upload time (kept for reference; it no longer locks the sheet).
    uploaded_by_admin = models.BooleanField(default=False)
    original_filename = models.CharField(max_length=255)
    job_count = models.PositiveIntegerField(default=0)
    duplicates_skipped = models.PositiveIntegerField(default=0)
    missing_id_skipped = models.PositiveIntegerField(default=0)

    def save(self, *args, **kwargs):
        if self.uploaded_by_id and not self.uploaded_by_name:
            self.uploaded_by_name = self.uploaded_by.name
        super().save(*args, **kwargs)

    @property
    def uploader_name(self):
        return self.uploaded_by.name if self.uploaded_by_id else (self.uploaded_by_name or "Deleted user")

    def __str__(self):
        return f"{self.portal} sheet ({self.job_count} jobs)"


class Job(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, related_name="jobs")
    portal = models.ForeignKey(Portal, on_delete=models.CASCADE, related_name="jobs")
    job_id = models.CharField(max_length=200)
    degree = models.CharField(max_length=300, default="-")
    job_title = models.CharField(max_length=300, default="-")
    specialty = models.CharField(max_length=300, default="-")
    city = models.CharField(max_length=200, default="-")
    state = models.CharField(max_length=200, default="-")
    bill_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=100, default="-")
    extra = models.JSONField(default=dict, blank=True)
    custom = models.JSONField(default=dict, blank=True)  # {MappingOption.key: value}

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["portal", "job_id"], name="uniq_portal_job_id"),
        ]
        indexes = [
            models.Index(fields=["job_title"]),
            models.Index(fields=["specialty"]),
            models.Index(fields=["city"]),
            models.Index(fields=["state"]),
            models.Index(fields=["status"]),
            models.Index(fields=["bill_rate"]),
        ]

    def __str__(self):
        return f"{self.portal_id}:{self.job_id}"


class PendingUpload(models.Model):
    """Parsed preview held between 'upload' and 'confirm' so both see identical data."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    portal = models.ForeignKey(Portal, on_delete=models.CASCADE, related_name="+")
    filename = models.CharField(max_length=255)
    payload = models.JSONField()  # {"rows": [...], "stats": {...}}
    # Pk of the portal's sheet when the preview was made (None = portal was empty).
    base_sheet_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Action(models.TextChoices):
    UPLOAD = "upload", "Uploaded"
    REPLACE = "replace", "Replaced"
    DELETE = "delete", "Deleted"
    DELETE_ALL = "delete_all", "Deleted all"


class ActivityLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="activity",
    )
    user_name = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=20, choices=Action.choices)
    portal = models.ForeignKey(Portal, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+")
    portal_name = models.CharField(max_length=100, blank=True)
    details = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.user_id and not self.user_name:
            self.user_name = self.user.name
        super().save(*args, **kwargs)

    @property
    def actor_name(self):
        return self.user.name if self.user_id else (self.user_name or "Deleted user")

    def __str__(self):
        return f"{self.actor_name} {self.get_action_display()} {self.portal_name}".strip()
