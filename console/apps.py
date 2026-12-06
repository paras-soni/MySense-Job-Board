from django.apps import AppConfig


class ConsoleConfig(AppConfig):
    """The Manage pages (admin-only). They replace day-to-day use of /admin/."""

    name = "console"
