"""One-click launcher (source install AND the packaged QSR-POS.exe).

  QSR-POS.exe                 start the POS (opens your browser)
  QSR-POS.exe --machine-id    print this computer's Machine ID and exit (send it to your vendor)
  QSR-POS.exe --no-browser    don't open the browser   |   --port 9000   use another port

Data (database, backups, secret key, license state) lives in the user's ~/.qsrpos folder,
so replacing the program file never touches sales data.
"""
import argparse
import os
import secrets
import socket
import sys
import threading
import webbrowser
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
sys.path.insert(0, str(BASE))


def lan_hosts():
    hosts = {"localhost", "127.0.0.1", "[::1]", socket.gethostname()}
    try:
        hosts.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    hosts.update(h for h in os.environ.get("QSR_EXTRA_HOSTS", "").split(",") if h)
    return hosts


def main():
    ap = argparse.ArgumentParser(description="QSR POS")
    ap.add_argument("--machine-id", action="store_true", help="print the Machine ID and exit")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    args = ap.parse_args()

    if args.machine_id:
        from pos import licensing
        print(licensing.machine_id())
        return

    data = Path(os.environ.get("QSR_DATA_DIR") or Path.home() / ".qsrpos")
    data.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("QSR_DATA_DIR", str(data))
    keyfile = data / "secret_key"
    if not keyfile.exists():
        keyfile.write_text(secrets.token_urlsafe(64))
        try:
            os.chmod(keyfile, 0o600)
        except OSError:
            pass
    hosts = lan_hosts()
    os.environ.setdefault("DJANGO_DEBUG", "0")
    os.environ.setdefault("DJANGO_SECRET_KEY", keyfile.read_text().strip())
    os.environ.setdefault("DATABASE_PATH", str(data / "db.sqlite3"))
    os.environ.setdefault("DJANGO_ALLOWED_HOSTS", ",".join(sorted(hosts)))
    os.environ.setdefault("DJANGO_SSL_REDIRECT", "0")      # plain http inside the shop
    os.environ.setdefault("DJANGO_SECURE_COOKIES", "0")
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

    import django
    django.setup()
    from django.core.management import call_command
    from django.core.management.commands.migrate import Command as Migrate
    call_command(Migrate(), interactive=False, verbosity=0)      # command objects: no filesystem discovery needed when frozen
    if not FROZEN:
        from django.contrib.staticfiles.management.commands.collectstatic import Command as Collect
        call_command(Collect(), interactive=False, verbosity=0)
    try:
        from pos.management.commands.backup import Command as Backup
        call_command(Backup(), verbosity=0)
    except Exception as e:
        print("Backup skipped:", e)

    from pos import licensing
    from config.version import VERSION
    from config.wsgi import application
    from waitress import serve

    url = f"http://localhost:{args.port}"
    print(f"\n=== QSR POS {VERSION} ===")
    print(f"Machine ID: {licensing.machine_id()}   (send this to your vendor to get your activation key)")
    print(f"Open: {url}")
    for ip in sorted(h for h in hosts if h[0].isdigit() and not h.startswith("127.")):
        print(f"  Tablets / phones on your Wi-Fi: http://{ip}:{args.port}")
    print("Keep this window open while you work. Close it to stop the POS.\n")
    if not args.no_browser:
        threading.Timer(2.0, webbrowser.open, [url]).start()
    serve(application, host="0.0.0.0", port=args.port, threads=8)


if __name__ == "__main__":
    main()
