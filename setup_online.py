"""Set up the online (PythonAnywhere) copy: write .env, migrate, collect static files.

    python setup_online.py yourname.pythonanywhere.com   # first time
    python setup_online.py                               # after updating the code
"""
import re
import secrets
import subprocess
import sys

from setup_lan import BASE_DIR, ENV_FILE, read_env


def main():
    env = read_env()
    if len(sys.argv) > 1:
        host = sys.argv[1].strip().lower()
        if not re.fullmatch(r"[a-z0-9_-]+(\.[a-z0-9_-]+)+", host):
            sys.exit("Give only the site name, e.g. yourname.pythonanywhere.com")
        env["ALLOWED_HOSTS"] = host
        env["CSRF_TRUSTED_ORIGINS"] = f"https://{host}"
    elif env.get("HTTPS_ONLY") != "1":
        sys.exit("Give the site name: python setup_online.py yourname.pythonanywhere.com")
    env.setdefault("SECRET_KEY", secrets.token_urlsafe(50))
    env.update({"DEBUG": "0", "HTTPS_ONLY": "1", "TRUST_X_REAL_IP": "1",
                "SQLITE_WAL": "0", "ENABLE_DJANGO_ADMIN": "0"})
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    ENV_FILE.chmod(0o600)
    print(f"Saved {ENV_FILE}")

    for command in (["migrate"], ["collectstatic", "--noinput"]):
        subprocess.run([sys.executable, "manage.py", *command], cwd=BASE_DIR, check=True)
    print("\nDone. Reload the web app on PythonAnywhere's Web tab.")


if __name__ == "__main__":
    main()
