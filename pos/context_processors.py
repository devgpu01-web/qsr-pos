from . import licensing
from .models import ShopSettings


def shell(request):
    status = licensing.current_status()
    ctx = {"shop": ShopSettings.load(), "nav_items": [], "license": status}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        cur = getattr(getattr(request, "resolver_match", None), "url_name", "")
        owner, role = user.is_owner, user.role
        items = []
        if owner or role == "CASHIER":
            items.append(("pos", "POS", "i-pos"))
        items.append(("kds", "KDS", "i-kds"))
        if owner or role == "CASHIER":
            items.append(("orders", "Orders", "i-orders"))
        items.append(("menu", "Menu", "i-menu"))
        if "inventory" in status.features:
            items.append(("inventory", "Stock", "i-box"))
        if owner:
            items.append(("owner", "Owner", "i-owner"))
        ctx["nav_items"] = [{"name": n, "label": l, "icon": i, "active": n == cur} for n, l, i in items]
    return ctx
