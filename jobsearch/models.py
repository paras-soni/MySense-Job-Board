from django.db import models

# (key, label) in the canonical column order.
FIELDS = [
    ("portal", "Portal"),
    ("job_id", "Job ID"),
    ("job_title", "Job title"),
    ("degree", "Degree"),
    ("specialty", "Specialty"),
    ("city", "City"),
    ("state", "State"),
    ("bill_rate", "Bill rate"),
    ("status", "Status"),
]
FIELD_KEYS = [k for k, _ in FIELDS]
FIELD_LABELS = dict(FIELDS)


class DisplaySetting(models.Model):
    """Single row: which result fields are shown by default on the Search page."""

    default_fields = models.JSONField(default=list)

    class Meta:
        verbose_name = "default result fields"
        verbose_name_plural = "default result fields"

    def __str__(self):
        return "Default result fields"
