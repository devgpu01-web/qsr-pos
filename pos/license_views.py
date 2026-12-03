import os
import sqlite3
import tempfile
from datetime import datetime

from django.conf import settings
from django.http import FileResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from config.version import RELEASED, VERSION

from . import licensing
from .decorators import role_required
from .security import client_ip, rate_limited


@never_cache
def activate(request):
    status = licensing.current_status()
    ctx = {"status": status, "machine_id": licensing.machine_id(), "error": "", "next": request.GET.get("next", "")}
    if request.method == "POST":
        if rate_limited(f"activate:{client_ip(request)}", 10, 600):
            ctx["error"] = "Too many attempts. Wait a few minutes."
            return render(request, "licensing/activate.html", ctx, status=429)
        try:
            licensing.install_license(request.POST.get("license", ""))
        except licensing.LicenseError as e:
            ctx["error"] = str(e)
            return render(request, "licensing/activate.html", ctx, status=400)
        return redirect("system" if request.POST.get("next") == "system" else "home")
    return render(request, "licensing/activate.html", ctx)


@role_required()
@never_cache
def system(request):
    st = licensing.current_status()
    return render(request, "licensing/system.html", {
        "status": st, "machine_id": licensing.machine_id(), "version": VERSION, "released": RELEASED, "p": st.payload})


def make_backup(dest_dir=None):
    """Consistent copy of the SQLite database (safe while the app is running)."""
    src = str(settings.DATABASES["default"]["NAME"])
    if not os.path.isfile(src):
        raise RuntimeError("database is not a file")
    dest_dir = dest_dir or tempfile.mkdtemp()
    path = os.path.join(dest_dir, f"qsr-backup-{datetime.now():%Y%m%d-%H%M}.sqlite3")
    a, b = sqlite3.connect(src), sqlite3.connect(path)
    with b:
        a.backup(b)
    a.close(); b.close()
    return path


@role_required()
@require_POST
def backup_download(request):
    return FileResponse(open(make_backup(), "rb"), as_attachment=True, filename=f"qsr-backup-{datetime.now():%Y%m%d-%H%M}.sqlite3")
