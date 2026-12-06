"""Create/update .env, then migrate and collect static files.

    python setup_lan.py 192.168.29.88   # first time, or when the IP changes
    python setup_lan.py                 # after updating the code
"""
import ipaddress
import secrets
import socket
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"


def read_env():
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def main():
    env = read_env()
    if len(sys.argv) > 1:
        try:
            ip = str(ipaddress.ip_address(sys.argv[1]))
        except ValueError:
            sys.exit(f"Not a valid IP address: {sys.argv[1]}")
        env["ALLOWED_HOSTS"] = ",".join([ip, "localhost", "127.0.0.1", socket.gethostname()])
    elif "ALLOWED_HOSTS" not in env:
        sys.exit("Give this PC's IP address: python setup_lan.py 192.168.29.88")
    env.setdefault("SECRET_KEY", secrets.token_urlsafe(50))
    env.setdefault("DEBUG", "0")
    env.setdefault("PORT", "8000")
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    print(f"Saved {ENV_FILE}")

    for command in (["migrate"], ["collectstatic", "--noinput"]):
        subprocess.run([sys.executable, "manage.py", *command], cwd=BASE_DIR, check=True)
    ip = env["ALLOWED_HOSTS"].split(",")[0]
    print(f"\nDone. Start with start_server.bat, then open http://{ip}:{env['PORT']}/")


if __name__ == "__main__":
    main()
