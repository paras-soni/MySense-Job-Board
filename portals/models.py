from django.db import models
from django.db.models.functions import Lower


class StandardField(models.TextChoices):
    JOB_ID = "job_id", "Job ID"
    DEGREE = "degree", "Degree"
    JOB_TITLE = "job_title", "Job title"
    SPECIALTY = "specialty", "Specialty"
    CITY = "city", "City"
    STATE = "state", "State"
    BILL_RATE = "bill_rate", "Bill rate"
    STATUS = "status", "Status"


def normalize_header(value):
    """Headers match ignoring case and extra whitespace."""
    return " ".join(str(value or "").split()).lower()


class MappingOption(models.Model):
    """A field a sheet column can be mapped to. Built-ins are seeded; admins add more."""

    key = models.CharField(max_length=20, unique=True)
    label = models.CharField(max_length=50)
    position = models.PositiveIntegerField(default=0)
    is_builtin = models.BooleanField(default=False)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [models.UniqueConstraint(Lower("label"), name="uniq_mapping_option_label_ci")]

    def __str__(self):
        return self.label

    @classmethod
    def labels(cls):
        """{key: label} in the admin's order."""
        return dict(cls.objects.values_list("key", "label"))


class Portal(models.Model):
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def has_job_id_mapping(self):
        return self.mappings.filter(standard_field=StandardField.JOB_ID).exists()


class PortalMapping(models.Model):
    portal = models.ForeignKey(Portal, on_delete=models.CASCADE, related_name="mappings")
    source_header = models.CharField(
        max_length=200, help_text="Exact column heading used in this portal's sheet."
    )
    standard_field = models.CharField(max_length=20)  # a MappingOption.key
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["portal", "position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["portal", "standard_field"], name="uniq_portal_standard_field"
            ),
            models.UniqueConstraint(
                "portal", Lower("source_header"), name="uniq_portal_source_header_ci"
            ),
        ]

    def save(self, *args, **kwargs):
        self.source_header = " ".join(self.source_header.split())
        super().save(*args, **kwargs)

    def __str__(self):
        label = MappingOption.labels().get(self.standard_field, self.standard_field)
        return f"{self.portal}: {self.source_header} → {label}"


class Status(models.Model):
    """Feeds the status filter dropdown only; sheet values are stored as-is."""

    value = models.CharField(max_length=50, unique=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "value"]
        verbose_name_plural = "statuses"

    def __str__(self):
        return self.value
