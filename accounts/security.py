"""Login lockout and login history."""
import math
from datetime import timedelta
from ipaddress import ip_address

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import LoginEvent, LoginThrottle

HISTORY_LIMIT = 5000  # oldest rows are dropped, so a flood of attempts cannot fill the disk


def client_ip(request):
    # X-Real-IP is only believed behind a proxy that sets it (TRUST_X_REAL_IP=1).
    raw = request.META.get("HTTP_X_REAL_IP") if settings.TRUST_X_REAL_IP else None
    try:
        return str(ip_address((raw or request.META.get("REMOTE_ADDR") or "").strip()))
    except ValueError:
        return ""


def _window():
    return timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)


def _row(email, ip, now):
    row, _ = LoginThrottle.objects.select_for_update().get_or_create(email=email, ip=ip)
    expired_lock = row.locked_until and row.locked_until <= now
    stale = row.last_failure_at and now - row.last_failure_at > _window()
    if expired_lock or (stale and not row.locked_until):
        row.failures, row.locked_until, row.last_failure_at = 0, None, None
    return row


@transaction.atomic
def reserve_attempt(email, ip):
    """Count an attempt *before* the password is checked, so that parallel requests
    cannot get extra guesses. Returns (minutes_locked, attempts_left_if_it_fails)."""
    now = timezone.now()
    rows = [
        (_row(email, ip, now), settings.LOGIN_MAX_ATTEMPTS),
        (_row("", ip, now), settings.LOGIN_MAX_ATTEMPTS_PER_IP),
    ]
    locks = [row.locked_until for row, _ in rows if row.locked_until]
    if locks:
        return math.ceil((max(locks) - now).total_seconds() / 60), 0
    left = []
    for row, limit in rows:
        row.failures += 1
        row.last_failure_at = now
        if row.failures >= limit:
            row.locked_until = now + _window()
        row.save()
        left.append(max(limit - row.failures, 0))
    return 0, min(left)


@transaction.atomic
def release_attempt(email, ip):
    """The password was right: forget this person's failures and the reserved attempt."""
    LoginThrottle.objects.filter(email=email, ip=ip).delete()
    row = LoginThrottle.objects.select_for_update().filter(email="", ip=ip).first()
    if row:
        row.failures = max(row.failures - 1, 0)
        if row.failures < settings.LOGIN_MAX_ATTEMPTS_PER_IP:
            row.locked_until = None
        row.save()


def unlock(email=None):
    """Clear lockouts for one email, or all of them."""
    qs = LoginThrottle.objects.all()
    if email is not None:
        qs = qs.filter(email=email.strip().lower())
    return qs.delete()[0]


def record(email, ip, outcome):
    event = LoginEvent.objects.create(email=email, ip=ip, outcome=outcome)
    LoginEvent.objects.filter(pk__lte=event.pk - HISTORY_LIMIT).delete()
