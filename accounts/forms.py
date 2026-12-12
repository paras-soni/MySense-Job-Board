from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from . import security
from .models import LoginOutcome

# One message for unknown email, wrong password and deactivated account, so the page
# never reveals which accounts exist.
WRONG = "Either username or password is wrong."


class LockoutAuthenticationForm(AuthenticationForm):
    def clean(self):
        email = (self.cleaned_data.get("username") or "").strip().lower()[:254]
        password = self.cleaned_data.get("password")
        if not email or not password:
            return self.cleaned_data
        ip = security.client_ip(self.request)
        minutes_locked, left = security.reserve_attempt(email, ip)
        if minutes_locked:
            security.record(email, ip, LoginOutcome.BLOCKED)
            raise ValidationError(
                f"Too many wrong attempts. Try again in {minutes_locked} "
                f"minute{'s' if minutes_locked != 1 else ''}."
            )
        self.cleaned_data["username"] = email
        try:
            data = super().clean()
        except ValidationError:
            security.record(email, ip, LoginOutcome.FAILED)
            if left:
                tail = f"{left} attempt{'s' if left != 1 else ''} left."
            else:
                tail = (f"No attempts left. Try again in "
                        f"{settings.LOGIN_LOCKOUT_MINUTES} minutes.")
            raise ValidationError(f"{WRONG} {tail}")
        security.release_attempt(email, ip)
        security.record(email, ip, LoginOutcome.SUCCESS)
        return data
