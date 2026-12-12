"""Server-side session timeouts and security headers."""
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.signals import user_logged_in
from django.contrib.auth.views import redirect_to_login
from django.dispatch import receiver
from django.http import HttpResponse
from django.urls import reverse

STARTED = "session_started"
SEEN = "session_seen"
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
def _start_clock(sender, request, user, **kwargs):
    request.session[STARTED] = request.session[SEEN] = time.time()


class SessionTimeoutMiddleware:
    """Logs out after SESSION_IDLE_SECONDS without activity, or SESSION_MAX_SECONDS in all."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated:
            return self.get_response(request)
        now = time.time()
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
