"""GSA per-diem rates (https://open.gsa.gov/api/perdiem/), looked up one place at a time.

Only two of the API's endpoints are needed for a search:
  city/{city}/state/{ST}/year/{year}   and   zip/{zip}/year/{year}
`year` is the federal fiscal year (FY2027 = October 2026 to September 2027).
"""
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache

BASE = "https://api.gsa.gov/travel/perdiem/v2/rates"
CACHE_SECONDS = 6 * 60 * 60
FY_MONTHS = [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]
MONTH_NAMES = {1: "January", 2: "February", 3: "March", 4: "April", 5: "May", 6: "June",
               7: "July", 8: "August", 9: "September", 10: "October", 11: "November", 12: "December"}


class GsaError(Exception):
    """A problem that can be shown to the user as is."""


def default_fiscal_year(today):
    """The federal fiscal year a date falls in: October starts the next one."""
    return today.year + 1 if today.month >= 10 else today.year


def calendar_year(fy, month):
    """Calendar year of `month` inside fiscal year `fy` (Oct-Dec belong to the year before)."""
    return fy - 1 if month >= 10 else fy


def city_url(city, state, year):
    return f"{BASE}/city/{urllib.parse.quote(city, safe='')}/state/{state}/year/{year}"


def zip_url(zip_code, year):
    return f"{BASE}/zip/{zip_code}/year/{year}"


def fetch(url):
    cached = cache.get(url)
    if cached is not None:
        return cached
    req = urllib.request.Request(url, headers={
        "X-Api-Key": settings.GSA_API_KEY, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise GsaError("The GSA API key was rejected. Ask the admin to check GSA_API_KEY.")
        if e.code == 429:
            raise GsaError("GSA's rate limit was reached. Wait a while and search again "
                           "(the admin can set a personal GSA_API_KEY for a higher limit).")
        if e.code in (400, 404):
            raise GsaError("No rates found for that place and year.")
        raise GsaError(f"The GSA service returned an error ({e.code}). Try again shortly.")
    except (urllib.error.URLError, socket.timeout, TimeoutError):
        raise GsaError("Could not reach the GSA service. Check the internet connection and try again.")
    try:
        data = json.loads(body)
    except ValueError:
        raise GsaError("The GSA service sent an unreadable answer. Try again shortly.")
    cache.set(url, data, CACHE_SECONDS)
    return data


def _num(v):
    try:
        f = float(str(v).replace("$", "").replace(",", ""))
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else f


def parse(data):
    """Destinations in a GSA answer: [{city, county, zip, state, mie, months:{1..12: lodging}}]."""
    out = []
    for block in (data or {}).get("rates") or []:
        rates = block.get("rate") or []
        if isinstance(rates, dict):
            rates = [rates]
        for r in rates:
            months = (r.get("months") or {}).get("month") or []
            if isinstance(months, dict):
                months = [months]
            by_month = {}
            for m in months:
                n, val = _num(m.get("number")), _num(m.get("value"))
                if n and val is not None:
                    by_month[int(n)] = val
            mie = _num(r.get("meals"))
            if mie is None or not by_month:
                continue
            out.append({
                "city": (r.get("city") or "").strip(), "county": (r.get("county") or "").strip(),
                "zip": str(r.get("zip") or "").strip(), "state": block.get("state") or r.get("state") or "",
                "mie": mie, "months": by_month,
            })
    return out


def money(n):
    s = f"{n:,.2f}".rstrip("0").rstrip(".") if isinstance(n, float) else f"{n:,}"
    return "$" + s


def build(dest, fy, month, days):
    """Everything the page shows for one destination."""
    if month not in dest["months"]:
        raise GsaError("GSA has no lodging rate for that month.")
    lodging, mie = dest["months"][month], dest["mie"]
    daily = lodging + mie
    return {
        "city": dest["city"], "county": dest["county"], "zip": dest["zip"], "state": dest["state"],
        "fy": fy, "month_name": MONTH_NAMES[month], "year": calendar_year(fy, month), "days": days,
        "lodging": money(lodging), "mie": money(mie), "daily": money(daily),
        "total": money(daily * days),
        "grid": [{"name": MONTH_NAMES[m][:3], "year": calendar_year(fy, m),
                  "lodging": money(dest["months"][m]) if m in dest["months"] else "-",
                  "now": m == month} for m in FY_MONTHS],
    }
