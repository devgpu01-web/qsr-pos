import json
import re
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib.auth import login as auth_login
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.views import LoginView as BaseLoginView
from django.core.exceptions import ValidationError
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractHour
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import services, whatsapp_service
from .decorators import role_required
from django.db import transaction
from .models import (User, AuditLog, Category, Customer, Material, MenuItem, Modifier, ModifierRecipeLine, Order, OrderItem,
                     Payment, RecipeLine, ShopSettings, StockMovement)
from .security import PinError, client_ip, rate_limited, verify_owner_pin

STAFF = ("CASHIER", "KITCHEN")
IDEM_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_:")


# ------------------------------------------------------------------ helpers
class ApiError(Exception):
    def __init__(self, message, status=400, code="invalid"):
        super().__init__(message)
        self.status, self.code = status, code


def api(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except services.OrderError as e:
            return JsonResponse({"ok": False, "error": str(e), "code": e.code}, status=400)
        except PinError as e:
            return JsonResponse({"ok": False, "error": str(e), "code": "pin"}, status=403)
        except ApiError as e:
            return JsonResponse({"ok": False, "error": str(e), "code": e.code}, status=e.status)
    return wrapper


def body(request):
    if len(request.body) > 64 * 1024:
        raise ApiError("Request too large.", 413)
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        raise ApiError("Bad request.")
    if not isinstance(data, dict):
        raise ApiError("Bad request.")
    return data


def idem_key(request, data):
    key = request.headers.get("Idempotency-Key") or data.get("idempotency_key") or ""
    key = str(key)
    if key and (len(key) > 64 or not set(key) <= IDEM_OK):
        raise ApiError("Bad idempotency key.")
    return key or None


def build_catalog():
    shop = ShopSettings.load()
    items = []
    qs = (MenuItem.objects.filter(is_active=True, category__is_active=True)
          .select_related("category").prefetch_related("modifiers"))
    for m in qs:
        items.append({
            "id": m.id, "name": m.name, "price": str(m.price), "cat": m.category_id,
            "veg": m.is_veg, "in_stock": m.in_stock,
            "mods": [{"id": x.id, "name": x.name, "price": str(x.price)} for x in m.modifiers.all() if x.is_active]})
    return {
        "shop": {"name": shop.name, "address": shop.address, "phone": shop.phone, "gstin": shop.gstin,
                 "fssai": shop.fssai, "footer": shop.receipt_footer, "gst_rate": str(shop.gst_rate),
                 "accepting_qr": shop.accepting_qr_orders},
        "categories": list(Category.objects.filter(is_active=True).values("id", "name")),
        "items": items}


def today_orders():
    return Order.objects.filter(business_date=timezone.localdate())


# ------------------------------------------------------------------ auth / shell
class LoginView(BaseLoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def get(self, request, *args, **kwargs):
        if not User.objects.exists():
            return redirect("setup")
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if rate_limited(f"login:{client_ip(request)}", 10, 300):
            return render(request, self.template_name, {"form": self.get_form(), "throttled": True}, status=429)
        return super().post(request, *args, **kwargs)


def home(request):
    if not User.objects.exists():
        return redirect("setup")
    if not request.user.is_authenticated:
        return redirect("login")
    if request.user.is_owner:
        return redirect("owner")
    return redirect("kds" if request.user.role == "KITCHEN" else "pos")


def forbidden(request, exception=None):
    return render(request, "403.html", status=403)


def csrf_failure(request, reason=""):
    if request.headers.get("Accept", "").startswith("application/json") or request.path.startswith(("/pos/api", "/orders/", "/order/place")):
        return JsonResponse({"ok": False, "error": "Session expired. Reload and sign in again.", "code": "csrf"}, status=403)
    return render(request, "403.html", {"csrf": True}, status=403)


@require_GET
def service_worker(request):
    resp = FileResponse(open(settings.BASE_DIR / "static" / "sw.js", "rb"), content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp


@require_GET
def manifest(request):
    shop = ShopSettings.load()
    return JsonResponse({
        "name": shop.name + " POS", "short_name": "POS", "start_url": "/", "scope": "/",
        "display": "standalone", "background_color": "#F5F5F7", "theme_color": "#F5F5F7",
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
    }, content_type="application/manifest+json")


@require_GET
def offline(request):
    return render(request, "offline.html")


# ------------------------------------------------------------------ POS
@role_required("CASHIER")
@never_cache
def pos(request):
    return render(request, "pos/pos.html", {"catalog": build_catalog()})


@role_required(*STAFF, api=True)
@require_GET
def api_catalog(request):
    return JsonResponse(build_catalog())


@role_required("CASHIER", api=True)
@require_POST
@api
def api_order(request):
    data = body(request)
    discount = services.dec(data.get("discount"), "Discount")
    if discount < 0:
        raise ApiError("Discount can't be negative.")
    approver, reason = None, str(data.get("discount_reason", "")).strip()[:120]
    if discount > 0:
        if len(reason) < 3:
            raise ApiError("Add a reason for the discount.", code="reason")
        if not request.user.is_owner:  # cashiers need the owner's 4-digit PIN
            approver = verify_owner_pin(request, data.get("owner_pin"))
    order, created = services.create_order(
        items=data.get("items"), source=Order.Source.POS, user=request.user,
        phone=data.get("customer_phone", ""), opt_in=bool(data.get("opt_in")),
        idempotency_key=idem_key(request, data), discount=discount, payments=data.get("payments"))
    if created and discount > 0:
        who = f" (approved by {approver.username})" if approver else ""
        services.record_audit(request.user, AuditLog.Action.DISCOUNT, order, "₹0", f"₹{discount}", reason + who)
    return JsonResponse({"ok": True, "created": created, "order_id": order.pk, "token": order.token_number,
                         "receipt": services.receipt_payload(order)})


@role_required(*STAFF, api=True)
@require_POST
@api
def api_stock(request, pk):
    item = get_object_or_404(MenuItem, pk=pk)
    in_stock = bool(body(request).get("in_stock"))
    if item.in_stock != in_stock:
        MenuItem.objects.filter(pk=pk).update(in_stock=in_stock, auto_86=False)
        services.record_audit(request.user, AuditLog.Action.STOCK, None, item.name,
                              "In stock" if in_stock else "Out of stock", "Stock toggle")
    return JsonResponse({"ok": True, "id": pk, "in_stock": in_stock})


# ------------------------------------------------------------------ KDS
def board_context():
    cols = []
    for key, label in (("PENDING", "Pending"), ("PREPARING", "Preparing"), ("READY", "Ready")):
        orders = list(today_orders().filter(status=key).prefetch_related("items").order_by("created_at"))
        for o in orders:
            o.ts = o.ready_at if key == "READY" and o.ready_at else o.created_at
            o.wa_ready = whatsapp_service.ready_link(o) if key == "READY" else ""
        cols.append({"key": key, "label": label, "orders": orders})
    return {"columns": cols}


@role_required(*STAFF)
@never_cache
def kds(request):
    return render(request, "pos/kds.html", board_context())


@role_required(*STAFF)
@never_cache
def kds_board(request):
    return render(request, "pos/_kds_board.html", board_context())


@role_required(*STAFF)
@require_POST
def kds_advance(request, pk):
    services.advance_order(pk, request.POST.get("from", ""))  # stale taps are ignored safely
    return render(request, "pos/_kds_board.html", board_context())


# ------------------------------------------------------------------ TV (public, zero PII)
def tv_context():
    now = timezone.now()
    ready = list(today_orders().filter(status="READY").order_by("-ready_at")[:24])
    prep = list(today_orders().filter(status__in=["PENDING", "PREPARING"]).order_by("created_at")[:40])
    for o in ready:
        o.fresh = bool(o.ready_at and now - o.ready_at < timedelta(seconds=30))
    return {"ready": ready, "preparing": prep}


@never_cache
def tv(request):
    return render(request, "pos/tv.html", tv_context())


@never_cache
def tv_board(request):
    return render(request, "pos/_tv_board.html", tv_context())


# ------------------------------------------------------------------ Orders
ORDER_FILTERS = (("all", "All"), ("active", "In kitchen"), ("unpaid", "Unpaid"), ("done", "Done"), ("cancelled", "Cancelled"))


def orders_context(request):
    q = request.GET.get("q", "").strip().lstrip("#")[:40]
    f = request.GET.get("f", "all")
    f = f if f in dict(ORDER_FILTERS) else "all"
    base = today_orders()
    if q:   # digits: token (short) or phone fragment; text: item name
        if q.isdigit():
            cond = Q(customer_phone__contains=q)
            if len(q) < 9:
                cond |= Q(token_number=int(q))
        else:
            cond = Q(items__name__icontains=q)
        base = base.filter(cond).distinct()
    rules = {"active": Q(status__in=["PENDING", "PREPARING", "READY"]), "done": Q(status="COMPLETED"),
             "unpaid": Q(payment_status="UNPAID") & ~Q(status="CANCELLED"), "cancelled": Q(status="CANCELLED")}
    counts = {k: (base.filter(rules[k]).count() if k != "all" else base.count()) for k, _ in ORDER_FILTERS}
    qs = base.filter(rules[f]) if f != "all" else base
    page = Paginator(qs.prefetch_related("items", "payments").order_by("-created_at"), 20).get_page(request.GET.get("page"))
    orders = list(page.object_list)
    for o in orders:
        o.wa_confirm = whatsapp_service.order_confirmation_link(o)
        o.wa_ready = whatsapp_service.ready_link(o) if o.status == "READY" else ""
    return {"orders": orders, "page_obj": page, "q": q, "f": f, "orders_url": reverse("orders_list"),
            "filter_chips": [(k, label, counts[k]) for k, label in ORDER_FILTERS]}


@role_required("CASHIER")
@never_cache
def orders(request):
    return render(request, "pos/orders.html", orders_context(request))


@role_required("CASHIER")
@never_cache
def orders_list(request):
    return render(request, "pos/_orders_list.html", {**orders_context(request), "oob": True})


@role_required("CASHIER", api=True)
@require_GET
def order_receipt(request, pk):
    order = get_object_or_404(Order.objects.prefetch_related("items", "payments"), pk=pk)
    return JsonResponse({"ok": True, "receipt": services.receipt_payload(order)})


@role_required("CASHIER", api=True)
@require_POST
@api
def order_action(request, pk):
    order = get_object_or_404(Order, pk=pk)
    data = body(request)
    action = data.get("action")
    if action == "pay":
        services.mark_paid(order, data.get("cash"), data.get("upi"))
        return JsonResponse({"ok": True})
    if action == "cancel":
        reason = str(data.get("reason", "")).strip()
        if len(reason) < 3:
            raise ApiError("Add a reason.", code="reason")
        approver = None if request.user.is_owner else verify_owner_pin(request, data.get("pin"), order=order)
        services.cancel_order(order, request.user, reason, approver)
        return JsonResponse({"ok": True})
    raise ApiError("Unknown action.")


# ------------------------------------------------------------------ Menu (stock board)
@role_required(*STAFF)
@never_cache
def menu(request):
    cats = Category.objects.filter(is_active=True).prefetch_related("items")
    return render(request, "pos/menu.html", {"cats": cats})


# ------------------------------------------------------------------ Owner dashboard
def _hour_bars(counts):
    hours = list(range(min([9, *counts]), max([22, *counts]) + 1))
    peak = max(counts.values(), default=0)
    w, gap, base = 34, 8, 110
    bars = []
    for i, hr in enumerate(hours):
        c = counts.get(hr, 0)
        h = round(c / peak * base) if peak else 0
        label = f"{hr % 12 or 12}{'a' if hr < 12 else 'p'}"
        bars.append({"x": i * (w + gap), "y": base - h, "h": max(h, 2 if c else 0), "w": w, "count": c,
                     "label": label, "cx": i * (w + gap) + w / 2, "peak": bool(peak) and c == peak})
    return {"bars": bars, "width": len(hours) * (w + gap) - gap, "base": base}


@role_required()
@never_cache
def owner(request):
    live = today_orders().exclude(status="CANCELLED")
    paid = live.filter(payment_status="PAID")
    sales = paid.aggregate(s=Sum("total"), n=Count("id"))
    pay = {r["method"]: r["s"] for r in Payment.objects.filter(order__in=paid).values("method").annotate(s=Sum("amount"))}
    cash, upi = pay.get("CASH") or 0, pay.get("UPI") or 0
    counts = {r["h"]: r["c"] for r in live.annotate(h=ExtractHour("created_at")).values("h").annotate(c=Count("id"))}
    top = list(OrderItem.objects.filter(order__in=live).values("name").annotate(q=Sum("qty")).order_by("-q")[:6])
    top_max = top[0]["q"] if top else 1
    for t in top:
        t["w"] = round(t["q"] / top_max * 220)
    shop = ShopSettings.load()
    optin = Customer.objects.filter(opted_in=True).order_by("-last_order_at")
    return render(request, "pos/owner.html", {
        "sales": sales["s"] or 0, "bills": sales["n"], "cash": cash, "upi": upi,
        "cash_pct": round(cash / (cash + upi) * 100) if (cash + upi) else 0,
        "avg": round((sales["s"] or 0) / sales["n"]) if sales["n"] else 0,
        "unpaid": live.filter(payment_status="UNPAID").aggregate(s=Sum("total"))["s"] or 0,
        "cancelled_today": today_orders().filter(status="CANCELLED").count(),
        "hours": _hour_bars(counts), "top": top,
        "alerts": AuditLog.objects.filter(action__in=AuditLog.ALERT_ACTIONS)[:60],
        "low_stock": [m for m in Material.objects.filter(is_active=True) if m.status != "ok"][:8],
        "optin_count": optin.count(),
        "broadcast": [{"phone": c.phone, "link": whatsapp_service.broadcast_link(c.phone, shop.broadcast_text)}
                      for c in optin[:30]],
        "broadcast_text": shop.broadcast_text,
    })


# ------------------------------------------------------------------ Public QR menu
@never_cache
def qr_menu(request):
    return render(request, "order/menu.html", {"catalog": build_catalog()})


@never_cache
@require_GET
def qr_stock(request):
    return JsonResponse({str(i): s for i, s in MenuItem.objects.filter(is_active=True).values_list("id", "in_stock")})


@require_POST
@api
def qr_place(request):
    shop = ShopSettings.load()
    if not shop.accepting_qr_orders:
        raise ApiError("Online ordering is paused. Please order at the counter.", 403, "closed")
    if rate_limited(f"qr:{client_ip(request)}", 8, 600):
        raise ApiError("Too many orders from this device. Please order at the counter.", 429, "rate")
    data = body(request)
    phone = services.normalize_phone(data.get("phone", ""))
    if not phone:
        raise ApiError("Enter a valid 10-digit WhatsApp number.", code="phone")
    pay = "UPI" if data.get("pay") == "UPI" else "COUNTER"
    order, _ = services.create_order(
        items=data.get("items"), source=Order.Source.QR, phone=phone, opt_in=bool(data.get("opt_in")),
        idempotency_key=idem_key(request, data), pay_intent=pay)
    return JsonResponse({"ok": True, "token": order.token_number,
                         "track_url": reverse("qr_track", args=[order.public_id])})


def _track_ctx(public_id):
    order = get_object_or_404(Order.objects.prefetch_related("items"), public_id=public_id)
    stages = ["PENDING", "PREPARING", "READY"]
    idx = stages.index(order.status) if order.status in stages else (3 if order.status == "COMPLETED" else -1)
    return {"order": order, "idx": idx, "stages": [("Received", 0), ("Preparing", 1), ("Ready", 2)],
            "upi_link": services.upi_link(order) if order.pay_intent == "UPI" and order.payment_status == "UNPAID" else "",
            "wa_link": whatsapp_service.shop_chat_link(order)}


@never_cache
def qr_track(request, public_id):
    return render(request, "order/track.html", _track_ctx(public_id))


@never_cache
def qr_track_status(request, public_id):
    return render(request, "order/_track_status.html", _track_ctx(public_id))


# ------------------------------------------------------------------ Raw-material inventory
def material_payload(m):
    return {"id": m.id, "name": m.name, "unit": m.unit, "stock": str(m.stock), "low": str(m.low_level),
            "status": m.status, "text": m.text}


@role_required(*STAFF)
@never_cache
def inventory(request):
    mats = [material_payload(m) for m in Material.objects.filter(is_active=True)]
    return render(request, "pos/inventory.html", {"materials": mats})


@role_required(*STAFF)
@never_cache
def inventory_history(request):
    q = request.GET.get("q", "").strip()[:60]
    kind = request.GET.get("kind", "")
    qs = StockMovement.objects.select_related("material")
    if q:
        qs = qs.filter(Q(material__name__icontains=q) | Q(username__icontains=q) | Q(note__icontains=q))
    if kind in StockMovement.Kind.values:
        qs = qs.filter(kind=kind)
    else:
        kind = ""
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    ctx = {"page_obj": page, "q": q, "kind": kind, "kinds": StockMovement.Kind.choices, "url": reverse("inventory_history")}
    if request.headers.get("HX-Request"):
        return render(request, "pos/_history_rows.html", {**ctx, "oob": True})
    return render(request, "pos/history.html", ctx)


@role_required(*STAFF, api=True)
@require_POST
@api
def api_stock_move(request, pk):
    material = get_object_or_404(Material, pk=pk, is_active=True)
    data = body(request)
    key = idem_key(request, data)
    if key:
        dup = StockMovement.objects.filter(idempotency_key=key).first()
        if dup:
            material.refresh_from_db()
            return JsonResponse({"ok": True, "material": material_payload(material), "duplicate": True})
    kind, qty = data.get("kind"), services.dec3(data.get("qty"))
    note = str(data.get("note", "")).strip()[:120]
    approver = None
    if kind == "purchase":
        if qty <= 0:
            raise ApiError("Enter how much you received.")
        delta, mk = qty, StockMovement.Kind.PURCHASE
    elif kind in ("waste", "adjust"):
        if len(note) < 3:
            raise ApiError("Add a short reason.", code="reason")
        if not request.user.is_owner:  # waste / corrections are the classic theft cover: owner PIN
            approver = verify_owner_pin(request, data.get("pin"))
        if kind == "waste":
            if qty <= 0:
                raise ApiError("Enter how much was wasted.")
            delta, mk = -qty, StockMovement.Kind.WASTE
        else:
            if qty < 0:
                raise ApiError("Counted stock can't be negative.")
            delta, mk = qty - material.stock, StockMovement.Kind.ADJUST
    else:
        raise ApiError("Unknown stock action.")
    before = material.text
    with transaction.atomic():
        services.move_stock(material, delta, mk, request.user, note, key=key)
        services.sync_availability([material.pk])
        material.refresh_from_db()
        if kind != "purchase":
            who = f" (approved by {approver.username})" if approver else ""
            services.record_audit(request.user, AuditLog.Action.STOCK_ADJ, None, f"{material.name}: {before}",
                                  material.text, f"{mk.label}: {note}{who}")
    return JsonResponse({"ok": True, "material": material_payload(material)})


@role_required(api=True)  # owner only
@require_POST
@api
def api_material(request):
    data = body(request)
    name = str(data.get("name", "")).strip()[:60]
    if len(name) < 2:
        raise ApiError("Give the material a name.")
    low = services.dec3(data.get("low"), "Alert level")
    if low < 0:
        raise ApiError("Alert level can't be negative.")
    if data.get("id"):
        m = get_object_or_404(Material, pk=data["id"])
        if Material.objects.filter(name__iexact=name).exclude(pk=m.pk).exists():
            raise ApiError("A material with that name already exists.")
        m.name, m.low_level = name, low
        if data.get("archive"):
            m.is_active = False
        m.save()
    else:
        unit = data.get("unit")
        if unit not in Material.Unit.values:
            raise ApiError("Pick a unit.")
        if Material.objects.filter(name__iexact=name).exists():
            raise ApiError("A material with that name already exists.")
        opening = services.dec3(data.get("opening"), "Opening stock")
        if opening < 0:
            raise ApiError("Opening stock can't be negative.")
        with transaction.atomic():
            m = Material.objects.create(name=name, unit=unit, low_level=low)
            if opening:
                services.move_stock(m, opening, StockMovement.Kind.PURCHASE, request.user, "Opening stock")
            m.refresh_from_db()
    return JsonResponse({"ok": True, "material": material_payload(m), "archived": not m.is_active})


@role_required()
@never_cache
def recipes(request):
    mats = [material_payload(m) for m in Material.objects.filter(is_active=True)]
    items = [{"id": i.id, "name": i.name, "cat": i.category.name, "lines": [{"material": r.material_id, "qty": str(r.qty.normalize())} for r in i.recipe.all()]}
             for i in MenuItem.objects.filter(is_active=True).select_related("category").prefetch_related("recipe")]
    mods = [{"id": m.id, "name": m.name, "lines": [{"material": r.material_id, "qty": str(r.qty.normalize())} for r in m.recipe.all()]}
            for m in Modifier.objects.filter(is_active=True).prefetch_related("recipe")]
    return render(request, "pos/recipes.html", {"data": {"materials": mats, "items": items, "mods": mods}})


@role_required(api=True)  # owner only
@require_POST
@api
def api_recipe(request):
    data = body(request)
    kind, obj_id = data.get("type"), data.get("id")
    if kind == "item":
        obj, model, fk = get_object_or_404(MenuItem, pk=obj_id), RecipeLine, "menu_item"
    elif kind == "modifier":
        obj, model, fk = get_object_or_404(Modifier, pk=obj_id), ModifierRecipeLine, "modifier"
    else:
        raise ApiError("Unknown recipe type.")
    lines, seen = [], set()
    for raw in data.get("lines") or []:
        try:
            mid = int(raw["material"])
        except (KeyError, TypeError, ValueError):
            raise ApiError("Pick a material for every row.")
        qty = services.dec3(raw.get("qty"))
        if qty <= 0:
            raise ApiError("Every ingredient needs a quantity above zero.")
        if mid in seen:
            raise ApiError("An ingredient is listed twice.")
        seen.add(mid)
        lines.append((mid, qty))
    mats = {m.id: m for m in Material.objects.filter(id__in=seen)}
    if len(mats) != len(seen):
        raise ApiError("Unknown material.")
    with transaction.atomic():
        model.objects.filter(**{fk: obj}).delete()
        model.objects.bulk_create([model(**{fk: obj}, material=mats[mid], qty=q) for mid, q in lines])
        services.sync_availability(seen)
    return JsonResponse({"ok": True, "count": len(lines)})


# ------------------------------------------------------------------ Owner: menu editor
def _item_payload(i):
    return {"id": i.id, "name": i.name, "cat": i.category_id, "price": str(i.price), "veg": i.is_veg,
            "active": i.is_active, "in_stock": i.in_stock, "mods": [m.id for m in i.modifiers.all()]}


def _mod_payload(m):
    return {"id": m.id, "name": m.name, "price": str(m.price), "active": m.is_active}


@role_required()
@never_cache
def menu_manage(request):
    data = {
        "cats": [{"id": c.id, "name": c.name, "active": c.is_active} for c in Category.objects.all()],
        "items": [_item_payload(i) for i in MenuItem.objects.select_related("category").prefetch_related("modifiers")],
        "mods": [_mod_payload(m) for m in Modifier.objects.all()],
    }
    return render(request, "pos/menu_manage.html", {"data": data})


def _clean_name(data, label="Name"):
    name = str(data.get("name", "")).strip()[:60]
    if len(name) < 2:
        raise ApiError(f"{label} needs at least 2 letters.")
    return name


def _clean_price(data):
    price = services.dec(data.get("price"), "Price")
    if price < 0 or price > 100000:
        raise ApiError("Price must be between ₹0 and ₹1,00,000.")
    return price


@role_required(api=True)  # owner only
@require_POST
@api
def api_menu_item(request):
    data = body(request)
    name, price = _clean_name(data), _clean_price(data)
    category = get_object_or_404(Category, pk=data.get("category"))
    try:
        mod_ids = {int(x) for x in data.get("modifiers") or []}
    except (TypeError, ValueError):
        raise ApiError("Bad add-on list.")
    mods = list(Modifier.objects.filter(id__in=mod_ids))
    if len(mods) != len(mod_ids):
        raise ApiError("Unknown add-on.")
    with transaction.atomic():
        if data.get("id"):
            item = get_object_or_404(MenuItem, pk=data["id"])
            old = f"{item.name} · ₹{item.price} · {'shown' if item.is_active else 'hidden'}"
            item.name, item.price, item.category = name, price, category
        else:
            item, old = MenuItem(name=name, price=price, category=category, sort_order=MenuItem.objects.count()), "new item"
        item.is_veg, item.is_active = bool(data.get("is_veg")), bool(data.get("is_active", True))
        item.save()
        item.modifiers.set(mods)
        services.record_audit(request.user, AuditLog.Action.MENU_EDIT, None, old,
                              f"{item.name} · ₹{item.price} · {'shown' if item.is_active else 'hidden'}", "Menu editor")
    return JsonResponse({"ok": True, "item": _item_payload(item)})


@role_required(api=True)
@require_POST
@api
def api_menu_modifier(request):
    data = body(request)
    name, price = _clean_name(data, "Add-on name"), _clean_price(data)
    if data.get("id"):
        m = get_object_or_404(Modifier, pk=data["id"]); old = f"{m.name} · ₹{m.price}"
    else:
        m, old = Modifier(sort_order=Modifier.objects.count()), "new add-on"
    m.name, m.price, m.is_active = name, price, bool(data.get("is_active", True))
    m.save()
    services.record_audit(request.user, AuditLog.Action.MENU_EDIT, None, old, f"{m.name} · ₹{m.price}", "Add-on edited")
    return JsonResponse({"ok": True, "mod": _mod_payload(m)})


@role_required(api=True)
@require_POST
@api
def api_menu_category(request):
    data = body(request)
    name = _clean_name(data, "Category name")
    if data.get("id"):
        c = get_object_or_404(Category, pk=data["id"]); old = c.name
    else:
        c, old = Category(sort_order=Category.objects.count()), "new category"
    c.name, c.is_active = name, bool(data.get("is_active", True))
    c.save()
    services.record_audit(request.user, AuditLog.Action.MENU_EDIT, None, old, c.name, "Category edited")
    return JsonResponse({"ok": True, "cat": {"id": c.id, "name": c.name, "active": c.is_active}})


# ------------------------------------------------------------------ first-run setup (only while no users exist)
@never_cache
def setup(request):
    if User.objects.exists():
        return redirect("login")
    f = {k: request.POST.get(k, "").strip() for k in ("username", "shop", "gstin", "fssai", "upi", "whatsapp")}
    errors = []
    if request.method == "POST":
        pw, pw2, pin = request.POST.get("password", ""), request.POST.get("password2", ""), request.POST.get("pin", "")
        if not re.fullmatch(r"[\w.@+-]{3,40}", f["username"]):
            errors.append("Username: 3–40 letters, numbers or . _ - only.")
        if pw != pw2:
            errors.append("The two passwords don’t match.")
        else:
            try:
                validate_password(pw, user=User(username=f["username"]))
            except ValidationError as e:
                errors += e.messages
        if not re.fullmatch(r"\d{4}", pin):
            errors.append("The approval PIN must be exactly 4 digits.")
        if f["whatsapp"] and not services.normalize_phone(f["whatsapp"]):
            errors.append("WhatsApp number must be a 10-digit mobile number.")
        if not errors:
            with transaction.atomic():
                if User.objects.exists():
                    return redirect("login")
                shop = ShopSettings.load()
                shop.name = f["shop"] or shop.name
                shop.gstin, shop.fssai, shop.upi_id = f["gstin"][:15], f["fssai"][:14], f["upi"][:80]
                shop.whatsapp_number = services.normalize_phone(f["whatsapp"])
                shop.save()
                user = User(username=f["username"], role="OWNER", is_staff=True, is_superuser=True)
                user.set_password(pw)
                user.set_owner_pin(pin)
                user.save()
            auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect("home")
    return render(request, "registration/setup.html", {"errors": errors, "f": f})
