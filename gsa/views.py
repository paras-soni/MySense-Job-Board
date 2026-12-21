import re

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from jobsearch.states import BY_ABBR, STATES, spellings

from . import client

DAYS = 7  # a trip is always one week
CITY_RE = re.compile(r"[A-Za-z][A-Za-z .'\-]{0,59}")


def _int(text, default, low, high):
    try:
        n = int(str(text).strip())
    except (TypeError, ValueError):
        return default, False
    return (n, True) if low <= n <= high else (default, False)


@login_required
def gsa(request):
    if request.user.is_admin:  # a page for users, not for admins
        return redirect("home")

    today = timezone.localdate()
    fy_default = client.default_fiscal_year(today)
    g = request.GET
    mode = g.get("mode") if g.get("mode") in ("city", "zip") else "city"
    fy_text = g.get("fy", "").strip() or str(fy_default)
    month_text = g.get("month", "").strip() or str(today.month)
    ctx = {
        "mode": mode, "fy": fy_text, "fy_default": fy_default, "days": DAYS,
        "fy_options": [fy_default, fy_default - 1],
        "month": month_text, "state": g.get("state", "").strip(), "city": " ".join(g.get("city", "").split()),
        "zip": g.get("zip", "").strip(),
        "states": STATES, "months": [(m, client.MONTH_NAMES[m]) for m in client.FY_MONTHS],
        "today_month": today.month, "results": None, "error": None,
    }
    if "go" not in g:  # first visit or tab switch: just the form
        return render(request, "gsa/gsa.html", ctx)

    fy, ok1 = _int(fy_text, fy_default, 2010, fy_default + 1)
    month, ok2 = _int(month_text, today.month, 1, 12)
    if not (ok1 and ok2):
        ctx["error"] = "Check the fiscal year and month."
        return render(request, "gsa/gsa.html", ctx)

    if mode == "zip":
        zip_code = ctx["zip"]
        if not re.fullmatch(r"\d{5}", zip_code):
            ctx["error"] = "Enter a 5-digit ZIP code."
            return render(request, "gsa/gsa.html", ctx)
        url = client.zip_url(zip_code, fy)
    else:
        both = spellings(ctx["state"])
        city = ctx["city"]
        if not both:
            ctx["error"] = "Choose a state."
        elif not CITY_RE.fullmatch(city):
            ctx["error"] = "Enter a city (state and city are both required)."
        if ctx["error"]:
            return render(request, "gsa/gsa.html", ctx)
        url = client.city_url(city, both[0], fy)

    try:
        dests = client.parse(client.fetch(url))
        if not dests:
            raise client.GsaError("No rates found for that place and year.")
        ctx["results"] = [client.build(d, fy, month, DAYS) for d in dests]
    except client.GsaError as e:
        ctx["error"] = str(e)
    return render(request, "gsa/gsa.html", ctx)
