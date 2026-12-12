# Login and logout use Django's built-in views (see urls.py).
from django.http import HttpResponse


def session_check(request):
    """Polled by open pages. It does not count as activity (see SessionTimeoutMiddleware)."""
    return HttpResponse(status=204 if request.user.is_authenticated else 401)
