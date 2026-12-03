"""Offline, hardware-bound licensing.

Flow: customer opens /activate/ -> sees this computer's Machine ID -> sends it to the vendor ->
vendor signs a license for that ID with their PRIVATE key (vendor tool, never shipped) ->
customer pastes the key. Verification uses only the embedded PUBLIC key, so no internet is needed.

Honest limits: this is a deterrent against casual copying/sharing, not DRM. Anyone who can edit the
Python source can remove it. Combine with a compiled build (see SELLING.md) and a signed EULA.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from django.utils import timezone

from config.version import RELEASED

from . import license_pubkey

PRODUCT = "qsr-pos"
PREFIX = "QSR1"
TRIAL_DAYS = 14
ALL_FEATURES = ("inventory", "qr_menu")


class LicenseError(Exception):
    def __init__(self, message, expired=False):
        super().__init__(message)
        self.expired = expired


@dataclass
class Status:
    kind: str                      # dev | licensed | outdated | trial | expired | locked
    ok: bool
    message: str = ""
    days_left: int | None = None
    payload: dict = field(default_factory=dict)
    features: tuple = ALL_FEATURES
    machine_id: str = ""

    @property
    def banner(self):
        if self.kind == "trial":
            return f"Free trial: {self.days_left} day{'s' if self.days_left != 1 else ''} left"
        if self.kind == "licensed" and self.days_left is not None and self.days_left <= 14:
            return f"License expires in {self.days_left} day{'s' if self.days_left != 1 else ''}. Renew to keep billing."
        return ""


# ------------------------------------------------------------------ helpers
def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def public_key():
    raw = license_pubkey.PUBLIC_KEY_B64.strip()
    if not raw:
        return None
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(raw))


def verify_signature(data: bytes, signature: bytes):
    from cryptography.exceptions import InvalidSignature
    key = public_key()
    if key is None:
        raise LicenseError("This build has no vendor key.")
    try:
        key.verify(signature, data)
    except InvalidSignature:
        raise LicenseError("This key is not genuine.")


def _raw_machine_id():
    try:
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                return winreg.QueryValueEx(k, "MachineGuid")[0]
        if sys.platform == "darwin":
            out = subprocess.check_output(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], text=True, timeout=5)
            return re.search(r'"IOPlatformUUID" = "([^"]+)"', out).group(1)
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            if os.path.exists(p):
                return Path(p).read_text().strip()
    except Exception:
        pass
    import platform
    return f"{uuid.getnode():x}-{platform.node()}"


def machine_id():
    """Stable 16-hex-digit fingerprint of this computer, e.g. 3F9A-12BC-77D0-AE41."""
    h = hashlib.sha256(("qsr-pos|" + _raw_machine_id()).encode()).hexdigest()[:16].upper()
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def parse_license(text):
    text = "".join((text or "").split())
    parts = text.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise LicenseError("That doesn’t look like a license key. Paste the whole key, starting with QSR1.")
    try:
        payload, sig = _b64d(parts[1]), _b64d(parts[2])
    except Exception:
        raise LicenseError("That license key is damaged. Copy it again.")
    verify_signature(payload, sig)
    try:
        data = json.loads(payload)
    except ValueError:
        raise LicenseError("That license key is damaged.")
    if data.get("product") != PRODUCT:
        raise LicenseError("This key is for a different product.")
    return data


def check_license(text, today):
    data = parse_license(text)
    if data.get("machine") != machine_id():
        raise LicenseError("This key was issued for a different computer.")
    exp = data.get("expires")
    if exp and date.fromisoformat(exp) < today:
        raise LicenseError(f"This license expired on {exp}.", expired=True)
    return data


# ------------------------------------------------------------------ persisted state (DB + signed file)
def data_dir():
    return Path(os.environ.get("QSR_DATA_DIR") or (Path.home() / ".qsrpos"))


def _file_key():
    return hashlib.sha256(("qsr-state|" + machine_id()).encode()).digest()


def _read_file():
    try:
        blob = json.loads((data_dir() / "state.json").read_text())
        body = json.dumps(blob["data"], sort_keys=True)
        if hmac.compare_digest(blob["mac"], hmac.new(_file_key(), body.encode(), "sha256").hexdigest()):
            return blob["data"]
    except Exception:
        pass
    return None


def _write_file(d):
    try:
        data_dir().mkdir(parents=True, exist_ok=True)
        body = json.dumps(d, sort_keys=True)
        (data_dir() / "state.json").write_text(json.dumps({"data": d, "mac": hmac.new(_file_key(), body.encode(), "sha256").hexdigest()}))
    except OSError:
        pass


def _iso(dt):
    return dt.astimezone(UTC).isoformat()


def load_state():
    """Merge DB + file: earliest trial start, latest clock reading. Survives a wiped DB or folder."""
    from .models import LicenseState
    now = timezone.now()
    row = LicenseState.objects.filter(pk=1).first()
    f = _read_file()
    starts = [x for x in (row and row.trial_started, f and datetime.fromisoformat(f["trial_started"])) if x]
    seens = [x for x in (row and row.last_seen, f and datetime.fromisoformat(f["last_seen"])) if x]
    trial_started = min(starts) if starts else now
    last_seen = max(seens) if seens else now
    text = (row.license_text if row else "") or (f or {}).get("license", "")
    state = {"trial_started": trial_started, "last_seen": last_seen, "license": text}
    _persist(state, row)
    return state


def _persist(state, row=None):
    from .models import LicenseState
    row = row or LicenseState.objects.filter(pk=1).first()
    if row is None:
        row = LicenseState(pk=1)
    row.trial_started, row.last_seen, row.license_text = state["trial_started"], state["last_seen"], state["license"]
    row.save()
    _write_file({"trial_started": _iso(state["trial_started"]), "last_seen": _iso(state["last_seen"]), "license": state["license"]})


# ------------------------------------------------------------------ status
_cache = {"t": 0.0, "s": None}
DEV = Status("dev", True, "Development build: licensing is not configured.")


def invalidate():
    _cache["t"] = 0.0
    _cache["s"] = None


def current_status():
    if public_key() is None:
        return DEV
    if _cache["s"] and time.monotonic() - _cache["t"] < 30:
        return _cache["s"]
    s = _compute()
    _cache.update(t=time.monotonic(), s=s)
    return s


def _compute():
    state = load_state()
    now = timezone.now()
    eff = max(now, state["last_seen"])           # rolling the clock back never helps
    if eff - state["last_seen"] > timedelta(minutes=5):
        state["last_seen"] = eff
        _persist(state)
    today, mid = timezone.localtime(eff).date(), machine_id()
    problem = ""
    if state["license"]:
        try:
            data = check_license(state["license"], today)
            until = data.get("updates_until")
            if until and date.fromisoformat(RELEASED) > date.fromisoformat(until):
                return Status("outdated", False, f"This version (built {RELEASED}) is newer than your update period (ended {until}). "
                              "Use the version you purchased, or ask your vendor to renew updates.", payload=data, machine_id=mid)
            exp = data.get("expires")
            left = (date.fromisoformat(exp) - today).days if exp else None
            return Status("licensed", True, payload=data, days_left=left, machine_id=mid,
                          features=tuple(data.get("features") or ALL_FEATURES))
        except LicenseError as e:
            if e.expired:
                return Status("expired", False, str(e), machine_id=mid)
            problem = str(e)
    remaining = state["trial_started"] + timedelta(days=TRIAL_DAYS) - eff
    if remaining.total_seconds() > 0:
        return Status("trial", True, problem, days_left=max(1, -(-int(remaining.total_seconds()) // 86400)), machine_id=mid)
    return Status("locked", False, problem or "Your free trial has ended. Activate a license to continue.", machine_id=mid)


def _rank(data):
    return date.fromisoformat(data["expires"]) if data.get("expires") else date.max


def install_license(text):
    """Validate for THIS machine and store. Refuses to downgrade to an older/shorter key."""
    text = "".join((text or "").split())
    state = load_state()
    today = timezone.localtime(max(timezone.now(), state["last_seen"])).date()
    data = check_license(text, today)
    if state["license"]:
        try:
            if _rank(check_license(state["license"], today)) > _rank(data):
                raise LicenseError("A longer license is already installed on this computer.")
        except LicenseError as e:
            if "longer" in str(e):
                raise
    state["license"] = text
    _persist(state)
    invalidate()
    return data


def has_feature(name):
    return name in current_status().features
