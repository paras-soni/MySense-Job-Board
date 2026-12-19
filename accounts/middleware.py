"""Server-side session timeouts and security headers."""
import secrets
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.contrib.auth.views import redirect_to_login
from django.dispatch import receiver
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone

from . import security
from .models import LoginOutcome, User

STARTED = "session_started"
SEEN = "session_seen"
TOKEN = "device_token"
TOUCH_EVERY = 60  # seconds; avoids a database write on every click

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


@receiver(user_logged_in)
def _start_session(sender, request, user, **kwargs):
    request.session[STARTED] = request.session[SEEN] = time.time()
    # One device at a time: this login replaces any other device's session.
    old = User.objects.filter(pk=user.pk).values("device_token", "device_ip", "email").first()
    if old and old["device_token"]:
        security.record(old["email"], old["device_ip"], LoginOutcome.SIGNED_OUT)
    token = secrets.token_urlsafe(24)
    ip = security.client_ip(request)
    when = timezone.now()
    User.objects.filter(pk=user.pk).update(device_token=token, device_ip=ip,
                                           signed_in_at=when, last_seen=when)
    request.session[TOKEN] = token


@receiver(user_logged_out)
def _end_session(sender, request, user, **kwargs):
    # Runs before the session is flushed. Only the device that is current is recorded and
    # frees the slot; a device that was already replaced was recorded at the new login.
    if user is None or not request.session.get(TOKEN):
        return
    cleared = User.objects.filter(pk=user.pk, device_token=request.session[TOKEN]).update(
        device_token="", device_ip="", signed_in_at=None, last_seen=None)
    if cleared:
        security.record(user.email, security.client_ip(request), LoginOutcome.SIGNED_OUT)


class SessionTimeoutMiddleware:
    """Logs out after SESSION_IDLE_SECONDS without activity, or SESSION_MAX_SECONDS in all."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated:
            return self.get_response(request)
        now = time.time()
        if (request.session.get(TOKEN) or "") != request.user.device_token:
            # Another device logged in since.
            logout(request)
            if request.path == reverse("session_check"):
                return HttpResponse(status=401)
            messages.warning(request, "You were signed out because your account was used on another device.")
            return redirect_to_login(request.get_full_path() if request.method == "GET" else "/")
        is_poll = request.path == reverse("session_check")
        seen = request.session.get(SEEN, 0)  # sessions from before this version end here
        if (now - seen > settings.SESSION_IDLE_SECONDS
                or now - request.session.get(STARTED, 0) > settings.SESSION_MAX_SECONDS):
            logout(request)
            if is_poll:
                return HttpResponse(status=401)
            messages.warning(request, "Your session ended. Please log in again.")
            return redirect_to_login(request.get_full_path() if request.method == "GET" else "/")
        if not is_poll and now - seen > TOUCH_EVERY:
            request.session[SEEN] = now
            User.objects.filter(pk=request.user.pk).update(last_seen=timezone.now())
        elif request.user.last_seen is None:  # signed in before this field existed
            User.objects.filter(pk=request.user.pk).update(
                last_seen=timezone.now(), signed_in_at=timezone.now())
        return self.get_response(request)


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith("/admin/"):  # Django admin uses its own inline code
            response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated or request.path == reverse("login"):
            # Pages with data must not be readable from the browser cache after logout.
            response.headers.setdefault("Cache-Control", "no-store")
        return response
