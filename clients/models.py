import re

from django.db import models


def norm(text):
    """Compare names ignoring case, spaces, underscores and punctuation."""
    return re.sub(r"[^a-z0-9]", "", text.casefold())


class Roster(models.TextChoices):
    MAIN = "main", "All clients"
    RS = "rs", "RightSourcing"


class ClientState(models.Model):
    """One client working in one state, in one of the two lists."""

    roster = models.CharField(max_length=4, choices=Roster.choices)
    state = models.CharField(max_length=2)  # two-letter code
    client = models.CharField(max_length=120)
    key = models.CharField(max_length=120, editable=False)  # norm(client), keeps names unique

    class Meta:
        ordering = ["state", "client"]
        constraints = [
            models.UniqueConstraint(fields=["roster", "state", "key"], name="uniq_roster_state_client"),
        ]

    def save(self, *args, **kwargs):
        self.client = " ".join(self.client.split())
        self.key = norm(self.client)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.state} - {self.client} ({self.roster})"


class ClientAlias(models.Model):
    """Another spelling of a main-list client (e.g. "Swiftwise" for ShiftWise), so searching
    either finds it."""

    client = models.CharField(max_length=120)
    alias = models.CharField(max_length=120)

    class Meta:
        ordering = ["client", "alias"]
