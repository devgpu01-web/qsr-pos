from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse


def role_required(*roles, api=False):
    """Allow the listed roles. OWNER (and superusers) always pass."""
    allowed = set(roles)

    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                if api:
                    return JsonResponse({"ok": False, "error": "Session expired. Sign in again."}, status=401)
                return redirect_to_login(request.get_full_path())
            if not (user.is_owner or user.role in allowed):
                if api:
                    return JsonResponse({"ok": False, "error": "Your role cannot do this."}, status=403)
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return deco
