from django.conf import settings
from django.core.cache import cache

from .models import AuditLog, User


class PinError(Exception):
    pass


def client_ip(request):
    if settings.TRUST_PROXY_HEADERS:
        fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def rate_limited(key, limit, window):
    """Counts this hit; True once `limit` hits were seen within `window` seconds."""
    cache.add(key, 0, window)
    try:
        n = cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)
        n = 1
    return n > limit


PIN_MAX_FAILS = 5
PIN_LOCK_SECONDS = 600


def verify_owner_pin(request, pin, *, order=None):
    """Server-side Owner PIN check with lockout. Returns the approving owner or raises PinError."""
    user = request.user
    key = f"pinfail:{user.pk}"
    if cache.get(key, 0) >= PIN_MAX_FAILS:
        raise PinError("Too many wrong PINs. Ask the owner to sign in directly (locked for 10 minutes).")
    pin = str(pin or "").strip()
    if len(pin) == 4 and pin.isdigit():
        for owner in User.objects.filter(is_active=True).exclude(owner_pin_hash=""):
            if owner.is_owner and owner.check_owner_pin(pin):
                cache.delete(key)
                return owner
    cache.add(key, 0, PIN_LOCK_SECONDS)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, PIN_LOCK_SECONDS)
    AuditLog.objects.create(
        user=user, username=user.username, action=AuditLog.Action.PIN_FAIL,
        token_number=getattr(order, "token_number", None), order_ref=getattr(order, "pk", None),
        reason="Wrong owner PIN entered")
    raise PinError("Wrong owner PIN.")
