import socket
import ssl
import sys
import urllib.request

from django.conf import settings
from django.core.management.base import BaseCommand

from gsa import client


class Command(BaseCommand):
    help = "Checks that this PC can reach the GSA per-diem API and shows the exact problem if not."

    def handle(self, *args, **opts):
        out = self.stdout.write
        out(f"Python {sys.version.split()[0]}, OpenSSL {ssl.OPENSSL_VERSION}")
        key = settings.GSA_API_KEY
        out("API key: " + ("DEMO_KEY (shared, limited)" if key == "DEMO_KEY" else "custom key set"))
        px = {k: v for k, v in urllib.request.getproxies().items() if k in ("http", "https")}
        out("Proxy seen by Python: " + (str(px) if px else "none"))
        try:
            out("DNS api.gsa.gov -> " + ", ".join(sorted({a[4][0] for a in socket.getaddrinfo("api.gsa.gov", 443)})))
        except OSError as e:
            out(f"DNS failed: {e}")
            return
        try:
            with socket.create_connection(("api.gsa.gov", 443), timeout=10):
                out("TCP 443: connected")
        except OSError as e:
            out(f"TCP 443 failed: {e}  (firewall / no internet / proxy needed)")
            return
        try:
            data = client.fetch(client.zip_url("10001", client.default_fiscal_year(__import__("datetime").date.today())))
            dests = client.parse(data)
            out(f"API OK: {len(dests)} rate(s) for ZIP 10001" + (f", e.g. {dests[0]['city']} M&IE ${dests[0]['mie']}" if dests else ""))
        except client.GsaError as e:
            out(f"API call failed: {e}")
