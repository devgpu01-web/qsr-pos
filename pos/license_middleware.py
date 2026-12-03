from django.http import JsonResponse
from django.shortcuts import redirect, render

from . import licensing

EXEMPT = ("/static/", "/activate/", "/sw.js", "/manifest.webmanifest", "/offline/")
FEATURE_PATHS = {"/inventory/": "inventory", "/order/": "qr_menu"}


class LicenseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        status = licensing.current_status()
        request.license = status
        path = request.path
        if status.ok:
            for prefix, feature in FEATURE_PATHS.items():
                if path.startswith(prefix) and feature not in status.features:
                    return render(request, "licensing/feature_locked.html", {"feature": feature}, status=403)
            return self.get_response(request)
        if path.startswith(EXEMPT):
            return self.get_response(request)
        wants_json = request.method != "GET" or "/api/" in path or request.headers.get("Accept", "").startswith("application/json")
        if request.headers.get("HX-Request"):
            resp = JsonResponse({"ok": False, "error": status.message, "code": "license"}, status=402)
            resp["HX-Redirect"] = "/activate/"
            return resp
        if wants_json:  # 402 (not 403) so the offline queue keeps its orders until a license is installed
            return JsonResponse({"ok": False, "error": status.message or "License required.", "code": "license"}, status=402)
        return redirect("/activate/")
