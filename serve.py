"""Run the app for the local network with Waitress: python serve.py"""
import os

from waitress import serve

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "jobsheets.settings")

from jobsheets.wsgi import application  # noqa: E402  (also loads .env)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    hosts = os.environ.get("ALLOWED_HOSTS", "").split(",")
    print(f"Job Sheets is running at http://{hosts[0] or 'localhost'}:{port}/")
    print("Keep this window open. Press Ctrl+C to stop.")
    # A single process is required: the one-upload-at-a-time lock lives in memory.
    serve(application, host="0.0.0.0", port=port, threads=16)
