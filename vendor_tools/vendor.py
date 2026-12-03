#!/usr/bin/env python3
"""VENDOR-ONLY tool. Never ship this file or the vendor_keys/ folder to customers.

  python vendor.py init    --app ../qsr_pos                     # make your signing keys, embed the public key in the app
  python vendor.py issue   --machine 3F9A-12BC-77D0-AE41 --customer "Ravi" --shop "Burger Barn" \
                           --expires 2027-12-31 --updates-until 2027-12-31 --features inventory,qr_menu
  python vendor.py package --app ../qsr_pos --out qsr-pos-customer.zip      # clean copy to give a customer
  python vendor.py update  --app ../qsr_pos --version 1.1.0 --out qsr-1.1.0.qsrupdate --notes "Bug fixes"
  python vendor.py verify  "QSR1...."                           # inspect a key
  python vendor.py list                                         # ledger of everything you issued
BACK UP vendor_keys/private_key.pem. If you lose it you can't issue licenses; if it leaks anyone can.
"""
import argparse
import base64
import csv
import getpass
import hashlib
import json
import os
import re
import sys
import uuid
import zipfile
from datetime import date
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HERE = Path(__file__).resolve().parent
KEYS = HERE / "vendor_keys"
LEDGER = HERE / "issued_licenses.csv"
EXCLUDE = re.compile(r"(^|/)(__pycache__|node_modules|backups|staticfiles|\.django_cache|\.git|\.venv|venv)(/|$)|\.pyc$|\.sqlite3(-\w+)?$|(^|/)(\.dev_secret_key|\.env|\.DS_Store)$")
NOT_IN_UPDATES = {"pos/license_pubkey.py"}


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def load_private():
    path = KEYS / "private_key.pem"
    if not path.exists():
        sys.exit("No keys yet. Run:  python vendor.py init --app ../qsr_pos")
    raw = path.read_bytes()
    try:
        return serialization.load_pem_private_key(raw, password=None)
    except TypeError:
        return serialization.load_pem_private_key(raw, password=getpass.getpass("Key passphrase: ").encode())


def public_b64(priv):
    return base64.b64encode(priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()


def cmd_init(a):
    if (KEYS / "private_key.pem").exists() and not a.force:
        sys.exit("Keys already exist (use --force only if you really mean to replace them: old licenses will stop working).")
    KEYS.mkdir(exist_ok=True)
    pw = getpass.getpass("Passphrase to protect the private key (blank = none): ").encode()
    priv = Ed25519PrivateKey.generate()
    enc = serialization.BestAvailableEncryption(pw) if pw else serialization.NoEncryption()
    (KEYS / "private_key.pem").write_bytes(priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc))
    os.chmod(KEYS / "private_key.pem", 0o600)
    (KEYS / "public_key.txt").write_text(public_b64(priv))
    target = Path(a.app) / "pos" / "license_pubkey.py"
    target.write_text("# Written by vendor.py init. This is the VENDOR PUBLIC key.\nPUBLIC_KEY_B64 = \"%s\"\n" % public_b64(priv))
    print(f"Keys created in {KEYS}\nPublic key embedded in {target}\nBack up vendor_keys/private_key.pem somewhere safe.")


def cmd_issue(a):
    priv = load_private()
    mid = a.machine.strip().upper()
    if not re.fullmatch(r"[0-9A-F]{4}(-[0-9A-F]{4}){3}", mid):
        sys.exit("Machine ID must look like 3F9A-12BC-77D0-AE41")
    for d in (a.expires, a.updates_until):
        if d and d != "perpetual":
            date.fromisoformat(d)
    payload = {"product": "qsr-pos", "license_id": uuid.uuid4().hex[:10], "customer": a.customer, "shop": a.shop,
               "machine": mid, "edition": a.edition, "features": [f for f in a.features.split(",") if f],
               "issued": date.today().isoformat(),
               "expires": None if a.expires in (None, "perpetual") else a.expires,
               "updates_until": None if a.updates_until in (None, "perpetual") else a.updates_until}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    key = f"QSR1.{b64u(raw)}.{b64u(priv.sign(raw))}"
    out = Path(a.out or HERE / "licenses" / f"{payload['license_id']}-{re.sub(r'[^A-Za-z0-9]+', '_', a.customer)}.lic")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(key + "\n")
    new = not LEDGER.exists()
    with open(LEDGER, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["license_id", "issued", "customer", "shop", "machine", "edition", "features", "expires", "updates_until"])
        w.writerow([payload["license_id"], payload["issued"], a.customer, a.shop, mid, a.edition, ",".join(payload["features"]), payload["expires"] or "perpetual", payload["updates_until"] or "included"])
    print(f"License saved to {out}\n\nSend this key to the customer (WhatsApp/email, one line):\n\n{key}\n")


def cmd_verify(a):
    parts = "".join(a.key.split()).split(".")
    raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
    sig = base64.urlsafe_b64decode(parts[2] + "=" * (-len(parts[2]) % 4))
    load_private().public_key().verify(sig, raw)
    print("Signature OK\n" + json.dumps(json.loads(raw), indent=2))


def cmd_list(a):
    print(LEDGER.read_text() if LEDGER.exists() else "Nothing issued yet.")


def app_files(app):
    app = Path(app)
    for p in sorted(app.rglob("*")):
        rel = p.relative_to(app).as_posix()
        if p.is_file() and not EXCLUDE.search(rel):
            yield rel, p


def cmd_package(a):
    app = Path(a.app)
    if not re.search(r'PUBLIC_KEY_B64 = "[A-Za-z0-9+/=]{40,}"', (app / "pos/license_pubkey.py").read_text()):
        sys.exit("Public key not embedded. Run `vendor.py init` first, or customers get an UNLICENSED build.")
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, p in app_files(app):
            z.write(p, "qsr_pos/" + rel)
    print(f"Customer package: {a.out}  (give this + a license key; customer runs start.bat / start.sh)")


def cmd_update(a):
    priv, app = load_private(), Path(a.app)
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        sys.exit("Version looks like 1.1.0")
    released = date.today().isoformat()
    contents = {}
    for rel, p in app_files(app):
        if rel not in NOT_IN_UPDATES:
            contents[rel] = p.read_bytes()
    contents["config/version.py"] = f'VERSION = "{a.version}"\nRELEASED = "{released}"\n'.encode()
    manifest = json.dumps({"product": "qsr-pos", "version": a.version, "released": released, "min_from": a.min_from, "notes": a.notes,
                           "files": {k: hashlib.sha256(v).hexdigest() for k, v in contents.items()}}, sort_keys=True).encode()
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", manifest)
        z.writestr("manifest.sig", base64.b64encode(priv.sign(manifest)))
        for rel, data in contents.items():
            z.writestr("app/" + rel, data)
    print(f"Signed update {a.version}: {a.out}\nCustomer installs with:  python manage.py apply_update {Path(a.out).name}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init"); s.add_argument("--app", required=True); s.add_argument("--force", action="store_true"); s.set_defaults(f=cmd_init)
    s = sub.add_parser("issue"); s.add_argument("--machine", required=True); s.add_argument("--customer", required=True); s.add_argument("--shop", default="")
    s.add_argument("--edition", default="standard"); s.add_argument("--features", default="inventory,qr_menu")
    s.add_argument("--expires", default="perpetual", help="YYYY-MM-DD or perpetual"); s.add_argument("--updates-until", default=None, help="YYYY-MM-DD or perpetual")
    s.add_argument("--out"); s.set_defaults(f=cmd_issue)
    s = sub.add_parser("verify"); s.add_argument("key"); s.set_defaults(f=cmd_verify)
    s = sub.add_parser("list"); s.set_defaults(f=cmd_list)
    s = sub.add_parser("package"); s.add_argument("--app", required=True); s.add_argument("--out", required=True); s.set_defaults(f=cmd_package)
    s = sub.add_parser("update"); s.add_argument("--app", required=True); s.add_argument("--version", required=True); s.add_argument("--out", required=True)
    s.add_argument("--min-from", default="1.0.0"); s.add_argument("--notes", default=""); s.set_defaults(f=cmd_update)
    a = ap.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
