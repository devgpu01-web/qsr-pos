import base64
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config.version import VERSION
from pos import licensing

PROTECTED = (".dev_secret_key", ".env", "db.sqlite3", "node_modules", "backups", "staticfiles", ".django_cache", "pos/license_pubkey.py")


def vtuple(v):
    return tuple(int(x) for x in v.split("."))


class Command(BaseCommand):
    help = "Install a signed .qsrupdate file from your vendor (verifies signature, license and file hashes, backs up first)."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--target", default=str(settings.BASE_DIR), help=argparse_help)
        parser.add_argument("--skip-migrate", action="store_true")

    def handle(self, *a, **o):
        target = Path(o["target"]).resolve()
        try:
            z = zipfile.ZipFile(o["file"])
            manifest_raw, sig = z.read("manifest.json"), base64.b64decode(z.read("manifest.sig"))
        except (OSError, KeyError, zipfile.BadZipFile, ValueError):
            raise CommandError("That is not a valid update file.")
        try:
            licensing.verify_signature(manifest_raw, sig)
        except licensing.LicenseError:
            raise CommandError("Update signature is NOT valid. Not installing.")
        m = json.loads(manifest_raw)
        if m.get("product") != licensing.PRODUCT:
            raise CommandError("This update is for a different product.")
        if vtuple(m["version"]) <= vtuple(VERSION):
            raise CommandError(f"Already on version {VERSION}; this update is {m['version']}.")
        if vtuple(VERSION) < vtuple(m.get("min_from", "0.0.0")):
            raise CommandError(f"Install version {m['min_from']} first, then this update.")
        st = licensing.current_status()
        if st.kind in ("licensed", "outdated"):
            until = st.payload.get("updates_until")
            if until and date.fromisoformat(m["released"]) > date.fromisoformat(until):
                raise CommandError(f"Your update period ended on {until}. Ask your vendor to renew it.")
        files = m["files"]
        for rel in files:
            p = PurePosixPath(rel)
            if p.is_absolute() or ".." in p.parts or any(rel == x or rel.startswith(x + "/") for x in PROTECTED):
                raise CommandError(f"Refusing unsafe path in update: {rel}")
            if hashlib.sha256(z.read("app/" + rel)).hexdigest() != files[rel]:
                raise CommandError(f"Corrupt file in update: {rel}")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        keep = target / "backups" / f"pre-update-{VERSION}-{stamp}"
        keep.mkdir(parents=True, exist_ok=True)
        try:
            from pos.license_views import make_backup
            make_backup(str(keep))
        except Exception as e:                      # fresh target / no DB yet
            self.stdout.write(f"(skipped DB backup: {e})")
        for rel in files:
            dest = target / rel
            if dest.exists():
                (keep / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, keep / rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read("app/" + rel))
        if not o["skip_migrate"]:
            subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], cwd=target, check=True)
            subprocess.run([sys.executable, "manage.py", "collectstatic", "--noinput"], cwd=target, check=False, capture_output=True)
        self.stdout.write(self.style.SUCCESS(f"Updated {VERSION} -> {m['version']}. Restart the app. Old files saved in {keep}"))


argparse_help = "Project folder to update (default: this one)."
