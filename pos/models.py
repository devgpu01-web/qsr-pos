import re
import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

phone_validator = RegexValidator(r"^[6-9]\d{9}$", "Enter a 10-digit Indian mobile number.")


def money(default=None, **kw):
    if default is not None:
        kw["default"] = default
    return models.DecimalField(max_digits=10, decimal_places=2, **kw)


class User(AbstractUser):
    class Role(models.TextChoices):
        CASHIER = "CASHIER", "Cashier"
        KITCHEN = "KITCHEN", "Kitchen"
        OWNER = "OWNER", "Owner"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CASHIER)
    owner_pin_hash = models.CharField(max_length=128, blank=True, editable=False)

    @property
    def is_owner(self):
        return self.is_superuser or self.role == self.Role.OWNER

    def set_owner_pin(self, pin):
        if not re.fullmatch(r"\d{4}", str(pin)):
            raise ValidationError("Owner PIN must be exactly 4 digits.")
        self.owner_pin_hash = make_password(str(pin))

    def check_owner_pin(self, pin):
        return bool(self.owner_pin_hash) and check_password(str(pin), self.owner_pin_hash)


class ShopSettings(models.Model):
    """Single-row table: shop identity printed on receipts + feature switches."""

    name = models.CharField(max_length=80, default="My Food Counter")
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    fssai = models.CharField("FSSAI number", max_length=14, blank=True)
    upi_id = models.CharField("UPI ID (VPA)", max_length=80, blank=True, help_text="e.g. shop@okicici")
    whatsapp_number = models.CharField(max_length=10, blank=True, validators=[phone_validator])
    gst_rate = models.DecimalField("GST %", max_digits=4, decimal_places=2, default=Decimal("5.00"),
                                   validators=[MinValueValidator(0)])
    receipt_footer = models.CharField(max_length=120, default="Thank you! Visit again.")
    broadcast_text = models.CharField(
        max_length=240, default="This weekend: Burger + Fries + Coke combo at a special price. Show this message at the counter!")
    accepting_qr_orders = models.BooleanField(default=True, help_text="Kill switch for the public QR menu.")

    class Meta:
        verbose_name = "shop settings"
        verbose_name_plural = "shop settings"

    def __str__(self):
        return self.name

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Category(models.Model):
    name = models.CharField(max_length=40)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class MenuItem(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="items")
    name = models.CharField(max_length=60)
    price = money(validators=[MinValueValidator(0)])
    is_veg = models.BooleanField(default=True)
    in_stock = models.BooleanField(default=True)
    auto_86 = models.BooleanField(default=False, editable=False, help_text="Switched off automatically because an ingredient ran out.")
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["category__sort_order", "sort_order", "name"]

    def __str__(self):
        return self.name


class Modifier(models.Model):
    """Add-on / combo / instruction. Only offered on the items it is linked to."""

    name = models.CharField(max_length=50)
    price = money(Decimal("0.00"), validators=[MinValueValidator(0)])
    items = models.ManyToManyField(MenuItem, related_name="modifiers", blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return f"{self.name} (+₹{self.price})" if self.price else self.name


class Customer(models.Model):
    phone = models.CharField(max_length=10, unique=True, validators=[phone_validator])
    name = models.CharField(max_length=60, blank=True)
    opted_in = models.BooleanField(default=False, help_text="Agreed to WhatsApp offers.")
    opted_in_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_order_at = models.DateTimeField(null=True, blank=True)
    orders_count = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.phone


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PREPARING = "PREPARING", "Preparing"
        READY = "READY", "Ready"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class Source(models.TextChoices):
        POS = "POS", "Counter"
        QR = "QR", "QR menu"

    class PayStatus(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PAID = "PAID", "Paid"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    business_date = models.DateField(default=timezone.localdate, db_index=True)
    token_number = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    source = models.CharField(max_length=3, choices=Source.choices, default=Source.POS)
    payment_status = models.CharField(max_length=6, choices=PayStatus.choices, default=PayStatus.UNPAID)
    pay_intent = models.CharField(max_length=7, blank=True)  # UPI / COUNTER (QR orders)
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    customer_phone = models.CharField(max_length=10, blank=True)

    subtotal = money(Decimal("0.00"))
    discount = money(Decimal("0.00"))
    tax = money(Decimal("0.00"))
    round_off = money(Decimal("0.00"))
    total = money(Decimal("0.00"))

    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="orders")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["business_date", "token_number"], name="uniq_token_per_day"),
        ]

    def __str__(self):
        return f"#{self.token_number} ({self.business_date})"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    menu_item = models.ForeignKey(MenuItem, null=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=60)          # snapshots: later menu edits never rewrite history
    is_veg = models.BooleanField(default=True)
    unit_price = money()
    qty = models.PositiveSmallIntegerField()
    modifiers = models.JSONField(default=list, blank=True)  # [{"name":..., "price": "30.00"}]
    line_total = money()

    @property
    def mod_text(self):
        return ", ".join(m["name"] for m in self.modifiers)


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "CASH", "Cash"
        UPI = "UPI", "UPI"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=4, choices=Method.choices)
    amount = money(validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(default=timezone.now)


class ImmutableError(Exception):
    pass


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableError("AuditLog rows are immutable.")

    def delete(self):
        raise ImmutableError("AuditLog rows are immutable.")

    def bulk_update(self, *args, **kwargs):
        raise ImmutableError("AuditLog rows are immutable.")


class AuditLog(models.Model):
    """Append-only. Enforced in Python (save/delete/queryset) AND by SQLite triggers (migration 0002)."""

    class Action(models.TextChoices):
        DISCOUNT = "DISCOUNT", "Discount applied"
        KOT_CANCEL = "KOT_CANCEL", "KOT cancelled"
        BILL_EDIT = "BILL_EDIT", "Paid bill voided"
        PIN_FAIL = "PIN_FAIL", "Wrong owner PIN"
        STOCK = "STOCK", "Stock toggled"
        STOCK_ADJ = "STOCK_ADJ", "Stock adjusted"
        MENU_EDIT = "MENU_EDIT", "Menu changed"

    ALERT_ACTIONS = (Action.DISCOUNT, Action.KOT_CANCEL, Action.BILL_EDIT, Action.PIN_FAIL, Action.STOCK_ADJ)

    timestamp = models.DateTimeField(default=timezone.now, editable=False, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    username = models.CharField(max_length=150)
    action = models.CharField(max_length=12, choices=Action.choices)
    token_number = models.PositiveIntegerField(null=True, blank=True)
    order_ref = models.PositiveIntegerField(null=True, blank=True)
    old_value = models.CharField(max_length=255, blank=True)
    new_value = models.CharField(max_length=255, blank=True)
    reason = models.CharField(max_length=255, blank=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-timestamp", "-id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableError("AuditLog rows are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("AuditLog rows are immutable.")

    def __str__(self):
        return f"{self.timestamp:%d %b %H:%M} {self.username} {self.action}"


# ---------------------------------------------------------------- raw-material inventory
def fmt_qty(value, unit):
    """1200 g -> '1.2 kg', 750 ml -> '750 ml', 12 pcs -> '12 pcs'."""
    v = Decimal(value)
    if unit in ("g", "ml") and abs(v) >= 1000:
        v, unit = v / 1000, ("kg" if unit == "g" else "L")
        return f"{format(v.quantize(Decimal('0.01')).normalize(), 'f')} {unit}"
    return f"{format(v.quantize(Decimal('0.001')).normalize(), 'f')} {unit}"


class Material(models.Model):
    class Unit(models.TextChoices):
        G = "g", "grams"
        ML = "ml", "millilitres"
        PCS = "pcs", "pieces"

    name = models.CharField(max_length=60, unique=True)
    unit = models.CharField(max_length=3, choices=Unit.choices, default=Unit.PCS)
    stock = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0"))
    low_level = models.DecimalField("Low-stock alert at", max_digits=12, decimal_places=3, default=Decimal("0"))
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def status(self):
        if self.stock <= 0:
            return "out"
        return "low" if self.low_level > 0 and self.stock <= self.low_level else "ok"

    @property
    def text(self):
        return fmt_qty(self.stock, self.unit)


class RecipeLine(models.Model):
    """How much of a raw material ONE unit of a menu item uses."""
    menu_item = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name="recipe")
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="item_lines")
    qty = models.DecimalField(max_digits=10, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["menu_item", "material"], name="uniq_item_material")]


class ModifierRecipeLine(models.Model):
    """Extra raw material used when an add-on (e.g. Extra Cheese) is chosen."""
    modifier = models.ForeignKey(Modifier, on_delete=models.CASCADE, related_name="recipe")
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="modifier_lines")
    qty = models.DecimalField(max_digits=10, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["modifier", "material"], name="uniq_mod_material")]


class StockMovement(models.Model):
    """Append-only ledger: every change to raw-material stock, with who/why."""

    class Kind(models.TextChoices):
        PURCHASE = "PURCHASE", "Received"
        SALE = "SALE", "Used by sale"
        REVERSAL = "REVERSAL", "Returned (cancelled)"
        WASTE = "WASTE", "Waste"
        ADJUST = "ADJUST", "Count correction"

    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    qty = models.DecimalField(max_digits=12, decimal_places=3)           # signed
    balance_after = models.DecimalField(max_digits=12, decimal_places=3)
    order_ref = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    token_number = models.PositiveIntegerField(null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    username = models.CharField(max_length=150, blank=True)
    note = models.CharField(max_length=120, blank=True)
    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableError("Stock ledger rows are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Stock ledger rows are immutable.")


class LicenseState(models.Model):
    """Single row: trial clock + installed license key (see licensing.py)."""
    trial_started = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    license_text = models.TextField(blank=True)
