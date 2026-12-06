"""Small presentation helpers shared by the pages."""

STATUS_PILLS = {"open": "ok", "on hold": "warn", "pending": "info", "filled": "info", "closed": ""}


def status_pill(value):
    """CSS class for a status pill, or None for a blank status (shown as plain '-')."""
    if not value or value == "-":
        return None
    return STATUS_PILLS.get(str(value).strip().casefold(), "")
