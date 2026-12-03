"""Business rules. Everything money-related is computed HERE, never trusted from the browser."""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import quote

from django.db import IntegrityError, transaction
from django.db.models import F, Max
from django.utils import timezone

from .models import (AuditLog, Customer, MenuItem, ModifierRecipeLine, Order, OrderItem, Payment, RecipeLine,
                     ShopSettings, StockMovement)

CENT = Decimal("0.01")
RUPEE = Decimal("1")
FIRST_TOKEN = 101
NEXT_STATUS = {Order.Status.PENDING: Order.Status.PREPARING,
               Order.Status.PREPARING: Order.Status.READY,
               Order.Status.READY: Order.Status.COMPLETED}


class OrderError(Exception):
    def __init__(self, message, code="invalid"):
        super().__init__(message)
        self.code = code


def q2(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def dec(value, label="Amount"):
    try:
        d = Decimal(str(value if value not in (None, "") else 0))
    except InvalidOperation:
        raise OrderError(f"{label} is not a number.")
    if not d.is_finite() or abs(d) > Decimal("1000000"):
        raise OrderError(f"{label} is out of range.")
    return q2(d)


def normalize_phone(raw):
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else ""


def record_audit(user, action, order=None, old="", new="", reason=""):
    return AuditLog.objects.create(
        user=user, username=getattr(user, "username", "system"), action=action,
        token_number=getattr(order, "token_number", None), order_ref=getattr(order, "pk", None),
        old_value=str(old)[:255], new_value=str(new)[:255], reason=str(reason)[:255])


# ---------------------------------------------------------------- pricing
def _price_lines(items):
    if not isinstance(items, list) or not items:
        raise OrderError("The order is empty.")
    if len(items) > 60:
        raise OrderError("Too many lines in one order.")
    try:
        ids = {int(i["id"]) for i in items}
    except (KeyError, TypeError, ValueError):
        raise OrderError("Malformed item.")
    menu = {m.id: m for m in MenuItem.objects.filter(id__in=ids, is_active=True).prefetch_related("modifiers")}
    lines = []
    for raw in items:
        try:
            item = menu.get(int(raw["id"]))
            qty = int(raw.get("qty", 1))
            mod_ids = [int(x) for x in dict.fromkeys(raw.get("modifiers") or [])]
        except (KeyError, TypeError, ValueError, AttributeError):
            raise OrderError("Malformed item.")
        if item is None:
            raise OrderError("An item on this order is no longer on the menu.", "stock")
        if not item.in_stock:
            raise OrderError(f"{item.name} is out of stock.", "stock")
        if not 1 <= qty <= 50:
            raise OrderError("Quantity must be between 1 and 50.")
        allowed = {m.id: m for m in item.modifiers.all() if m.is_active}
        mods = []
        for mid in mod_ids:
            if mid not in allowed:
                raise OrderError(f"That add-on isn't available for {item.name}.")
            mods.append(allowed[mid])
        unit = item.price + sum((m.price for m in mods), Decimal("0"))
        lines.append({
            "item": item, "qty": qty, "unit": q2(item.price), "mod_objs": mods,
            "mods": [{"name": m.name, "price": str(q2(m.price))} for m in mods],
            "line_total": q2(unit * qty)})
    return lines


def compute_totals(subtotal, discount, gst_rate):
    taxable = subtotal - discount
    tax = q2(taxable * gst_rate / 100)
    exact = taxable + tax
    total = exact.quantize(RUPEE, rounding=ROUND_HALF_UP)
    return {"tax": tax, "total": q2(total), "round_off": q2(total - exact)}


def _validate_payments(payments, total):
    out = []
    for p in payments or []:
        if not isinstance(p, dict):
            raise OrderError("Malformed payment.")
        method = str(p.get("method", "")).upper()
        if method not in ("CASH", "UPI"):
            raise OrderError("Unknown payment method.")
        amount = dec(p.get("amount"), "Payment")
        if amount < 0:
            raise OrderError("Payment can't be negative.")
        if amount > 0:
            out.append((method, amount))
    if sum((a for _, a in out), Decimal("0")) != total:
        raise OrderError("Cash + UPI must add up to the bill total.", "payment")
    return out


# ---------------------------------------------------------------- create
def _next_token(today):
    last = Order.objects.filter(business_date=today).aggregate(m=Max("token_number"))["m"]
    return (last or FIRST_TOKEN - 1) + 1


def create_order(*, items, source, user=None, phone="", opt_in=False, idempotency_key=None,
                 discount=0, payments=None, pay_intent=""):
    """Returns (order, created). Replaying the same idempotency key returns the original order."""
    if idempotency_key:
        existing = Order.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing, False

    shop = ShopSettings.load()
    lines = _price_lines(items)
    subtotal = sum((l["line_total"] for l in lines), Decimal("0"))
    discount = dec(discount, "Discount")
    if discount < 0 or discount > subtotal:
        raise OrderError("Discount can't be more than the bill.")
    calc = compute_totals(subtotal, discount, shop.gst_rate)
    pays = []
    if source == Order.Source.POS and calc["total"] > 0:
        pays = _validate_payments(payments, calc["total"])
    paid = source == Order.Source.POS
    phone = normalize_phone(phone)

    order = None
    for attempt in range(5):
        try:
            with transaction.atomic():
                today = timezone.localdate()
                order = Order.objects.create(
                    business_date=today, token_number=_next_token(today), source=source,
                    payment_status=Order.PayStatus.PAID if paid else Order.PayStatus.UNPAID,
                    pay_intent=pay_intent if pay_intent in ("UPI", "COUNTER") else "",
                    customer_phone=phone, subtotal=subtotal, discount=discount, tax=calc["tax"],
                    round_off=calc["round_off"], total=calc["total"],
                    idempotency_key=idempotency_key or None,
                    created_by=user if getattr(user, "is_authenticated", False) else None)
                OrderItem.objects.bulk_create([
                    OrderItem(order=order, menu_item=l["item"], name=l["item"].name, is_veg=l["item"].is_veg,
                              unit_price=l["unit"], qty=l["qty"], modifiers=l["mods"], line_total=l["line_total"])
                    for l in lines])
                Payment.objects.bulk_create([Payment(order=order, method=m, amount=a) for m, a in pays])
                deduct_for_order(order, lines, user)
            break
        except IntegrityError:
            if idempotency_key:
                existing = Order.objects.filter(idempotency_key=idempotency_key).first()
                if existing:
                    return existing, False
            if attempt == 4:
                raise
    if phone:
        _remember_customer(order, phone, opt_in)
    return order, True


def _remember_customer(order, phone, opt_in):
    now = timezone.now()
    customer, _ = Customer.objects.get_or_create(phone=phone)
    customer.last_order_at = now
    customer.orders_count += 1
    if opt_in and not customer.opted_in:
        customer.opted_in, customer.opted_in_at = True, now
    customer.save()
    Order.objects.filter(pk=order.pk).update(customer=customer)


# ---------------------------------------------------------------- state changes
def advance_order(pk, expected):
    """Atomic compare-and-set so double taps on two tablets can't skip a stage."""
    nxt = NEXT_STATUS.get(expected)
    if not nxt:
        return False
    now = timezone.now()
    stamp = {Order.Status.PREPARING: "started_at", Order.Status.READY: "ready_at",
             Order.Status.COMPLETED: "completed_at"}[nxt]
    return bool(Order.objects.filter(pk=pk, status=expected).update(status=nxt, **{stamp: now}))


def cancel_order(order, user, reason, approver=None):
    if order.status == Order.Status.CANCELLED:
        raise OrderError("This order is already cancelled.")
    was_paid = order.payment_status == Order.PayStatus.PAID
    unmade = order.status == Order.Status.PENDING   # not started yet: ingredients go back on the shelf
    old = f"{order.status} · {order.payment_status} · ₹{order.total}"
    with transaction.atomic():
        Order.objects.filter(pk=order.pk).update(
            status=Order.Status.CANCELLED, cancelled_at=timezone.now(), cancel_reason=reason[:120])
        by = f" (approved by {approver.username})" if approver and approver != user else ""
        record_audit(user, AuditLog.Action.BILL_EDIT if was_paid else AuditLog.Action.KOT_CANCEL,
                     order, old, "CANCELLED", reason + by)
        if unmade:
            restore_for_order(order, user)


def mark_paid(order, cash, upi):
    if order.status == Order.Status.CANCELLED or order.payment_status == Order.PayStatus.PAID:
        raise OrderError("This order can't take a payment.")
    pays = _validate_payments([{"method": "CASH", "amount": cash}, {"method": "UPI", "amount": upi}], order.total)
    with transaction.atomic():
        if not Order.objects.filter(pk=order.pk, payment_status=Order.PayStatus.UNPAID).update(
                payment_status=Order.PayStatus.PAID):
            raise OrderError("This order was already paid.")
        Payment.objects.bulk_create([Payment(order=order, method=m, amount=a) for m, a in pays])


# ---------------------------------------------------------------- presentation
def upi_link(order):
    shop = ShopSettings.load()
    if not shop.upi_id:
        return ""
    return (f"upi://pay?pa={quote(shop.upi_id)}&pn={quote(shop.name)}&am={order.total:.2f}"
            f"&cu=INR&tn={quote('Order #%s' % order.token_number)}")


def receipt_payload(order):
    shop = ShopSettings.load()
    cgst = q2(order.tax / 2)
    local = timezone.localtime(order.created_at)
    return {
        "order_id": order.pk, "token": order.token_number, "source": order.source,
        "when": local.strftime("%d %b %Y, %H:%M"),
        "shop": {"name": shop.name, "address": shop.address, "phone": shop.phone,
                 "gstin": shop.gstin, "fssai": shop.fssai, "footer": shop.receipt_footer},
        "items": [{"name": i.name, "qty": i.qty, "unit": str(i.unit_price), "total": str(i.line_total),
                   "mods": i.modifiers} for i in order.items.all()],
        "subtotal": str(order.subtotal), "discount": str(order.discount), "gst_rate": str(shop.gst_rate.normalize()),
        "cgst": str(cgst), "sgst": str(q2(order.tax - cgst)), "round_off": str(order.round_off),
        "total": str(order.total),
        "payments": [{"method": p.method, "amount": str(p.amount)} for p in order.payments.all()],
        "paid": order.payment_status == Order.PayStatus.PAID,
        "status": order.status, "customer_phone": order.customer_phone,
    }


# ---------------------------------------------------------------- raw-material stock
D3 = Decimal("0.001")


def dec3(value, label="Quantity"):
    try:
        d = Decimal(str(value if value not in (None, "") else 0))
    except InvalidOperation:
        raise OrderError(f"{label} is not a number.")
    if not d.is_finite() or abs(d) > Decimal("10000000"):
        raise OrderError(f"{label} is out of range.")
    return d.quantize(D3, rounding=ROUND_HALF_UP)


def move_stock(material, delta, kind, user=None, note="", order=None, key=None):
    """Atomically change stock and write the ledger row. Returns the new balance."""
    type(material).objects.filter(pk=material.pk).update(stock=F("stock") + delta)
    balance = type(material).objects.values_list("stock", flat=True).get(pk=material.pk)
    authed = getattr(user, "is_authenticated", False)
    StockMovement.objects.create(
        material=material, kind=kind, qty=delta, balance_after=balance, order_ref=getattr(order, "pk", None),
        token_number=getattr(order, "token_number", None), user=user if authed else None,
        username=user.username if authed else ("customer-qr" if order else "system"), note=note[:120], idempotency_key=key)
    return balance


def deduct_for_order(order, lines, user=None):
    use = {}
    items = {l["item"].id for l in lines}
    mods = {m.id for l in lines for m in l["mod_objs"]}
    item_rec = {}
    for r in RecipeLine.objects.filter(menu_item_id__in=items).select_related("material"):
        item_rec.setdefault(r.menu_item_id, []).append(r)
    mod_rec = {}
    for r in ModifierRecipeLine.objects.filter(modifier_id__in=mods).select_related("material"):
        mod_rec.setdefault(r.modifier_id, []).append(r)
    mats = {}
    for l in lines:
        for r in item_rec.get(l["item"].id, []):
            use[r.material_id] = use.get(r.material_id, Decimal("0")) + r.qty * l["qty"]; mats[r.material_id] = r.material
        for m in l["mod_objs"]:
            for r in mod_rec.get(m.id, []):
                use[r.material_id] = use.get(r.material_id, Decimal("0")) + r.qty * l["qty"]; mats[r.material_id] = r.material
    for mid, qty in use.items():
        move_stock(mats[mid], -qty, StockMovement.Kind.SALE, user, f"Order #{order.token_number}", order)
    sync_availability(use)


def restore_for_order(order, user=None):
    sold = StockMovement.objects.filter(order_ref=order.pk, kind=StockMovement.Kind.SALE).select_related("material")
    touched = []
    for m in sold:
        move_stock(m.material, -m.qty, StockMovement.Kind.REVERSAL, user, f"Order #{order.token_number} cancelled", order)
        touched.append(m.material_id)
    sync_availability(touched)


def sync_availability(material_ids):
    """Auto-86 items that can no longer be made; bring them back once restocked."""
    ids = set(material_ids)
    if not ids:
        return
    for item in MenuItem.objects.filter(recipe__material_id__in=ids).distinct():
        short = item.recipe.filter(material__stock__lt=F("qty")).select_related("material").first()
        if short and item.in_stock:
            MenuItem.objects.filter(pk=item.pk).update(in_stock=False, auto_86=True)
            record_audit(None, AuditLog.Action.STOCK, None, item.name, "Out of stock", f"Auto: {short.material.name} ran out")
        elif not short and item.auto_86 and not item.in_stock:
            MenuItem.objects.filter(pk=item.pk).update(in_stock=True, auto_86=False)
            record_audit(None, AuditLog.Action.STOCK, None, item.name, "In stock", "Auto: ingredients restocked")
