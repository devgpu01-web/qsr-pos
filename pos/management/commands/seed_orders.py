import random
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from pos import services
from pos.models import AuditLog, Customer, MenuItem, Order, OrderItem, Payment, User

NAMES = ["Aarav", "Diya", "Rohan", "Isha", "Kabir", "Meera", "Vihaan", "Anaya", "Arjun", "Saanvi"]


class Command(BaseCommand):
    help = "Create dummy customers, a week of past orders and a busy 'today' (kitchen, TV, owner dashboard)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=6, help="days of history")
        parser.add_argument("--past-only", action="store_true")
        parser.add_argument("--today-only", action="store_true")
        parser.add_argument("--force", action="store_true", help="add orders even if some already exist")

    def handle(self, *a, **o):
        self.rng = random.Random(42)
        self.cashier = User.objects.filter(username="cashier").first() or User.objects.filter(role="CASHIER").first()
        self.owner = User.objects.filter(username="owner").first() or User.objects.filter(role="OWNER").first()
        self.items = [i for i in MenuItem.objects.filter(is_active=True, in_stock=True).prefetch_related("modifiers")]
        if not self.items:
            return self.stdout.write("No menu yet — run seed_demo first.")
        today = timezone.localdate()
        if not o["today_only"] and (o["force"] or not Order.objects.filter(business_date__lt=today).exists()):
            for back in range(o["days"], 0, -1):
                self.past_day(today - timedelta(days=back))
            self.stdout.write(self.style.SUCCESS(f"Created {o['days']} days of order history."))
        if not o["past_only"] and (o["force"] or not Order.objects.filter(business_date=today).exists()):
            self.today(today)
            self.stdout.write(self.style.SUCCESS("Created today's orders (kitchen, TV board, owner dashboard)."))

    # ---------------------------------------------------------------- helpers
    def aware(self, day, hhmm):
        return timezone.make_aware(datetime.combine(day, hhmm))

    def basket(self):
        lines = []
        for it in self.rng.sample(self.items, k=self.rng.choice([1, 2, 2, 3])):
            mods = [m.id for m in it.modifiers.all() if m.is_active and self.rng.random() < 0.3]
            lines.append({"id": it.id, "qty": self.rng.choice([1, 1, 1, 2, 3]), "modifiers": mods})
        return lines

    def payments(self, lines, discount=0):
        priced = services._price_lines(lines)
        sub = sum(l["line_total"] for l in priced)
        total = services.compute_totals(sub, services.q2(discount), services.ShopSettings.load().gst_rate)["total"]
        mode = self.rng.choice(["CASH", "UPI", "UPI", "SPLIT"])
        if mode == "SPLIT" and total > 20:
            cash = services.q2(int(float(total) * self.rng.choice([0.3, 0.5, 0.6])))
            return [{"method": "CASH", "amount": str(cash)}, {"method": "UPI", "amount": str(total - cash)}]
        return [{"method": mode if mode != "SPLIT" else "CASH", "amount": str(total)}]

    def phone(self):
        return "9" + "".join(str(self.rng.randint(0, 9)) for _ in range(9)) if self.rng.random() < 0.45 else ""

    def make_pos(self, discount=0):
        for _ in range(5):
            try:
                lines = self.basket()
                return services.create_order(items=lines, source="POS", user=self.cashier, phone=self.phone(),
                                             opt_in=self.rng.random() < 0.6, discount=discount,
                                             payments=self.payments(lines, discount))[0]
            except services.OrderError:
                continue
        raise RuntimeError("Could not build a demo order")

    def stamp(self, order, ts, status, day=None, token=None, minutes_to_ready=9):
        f = {"created_at": ts, "status": status}
        if day:
            f.update(business_date=day, token_number=token)
        if status in ("PREPARING", "READY", "COMPLETED"):
            f["started_at"] = ts + timedelta(minutes=1)
        if status in ("READY", "COMPLETED"):
            f["ready_at"] = ts + timedelta(minutes=minutes_to_ready)
        if status == "COMPLETED":
            f["completed_at"] = ts + timedelta(minutes=minutes_to_ready + 2)
        Order.objects.filter(pk=order.pk).update(**f)
        Payment.objects.filter(order=order).update(created_at=ts)

    def audit(self, user, action, order, old, new, reason, ts):
        AuditLog.objects.create(timestamp=ts, user=user, username=getattr(user, "username", "system"), action=action,
                                token_number=order.token_number if order else None, order_ref=order.pk if order else None,
                                old_value=old, new_value=new, reason=reason)

    # ---------------------------------------------------------------- history
    def past_day(self, day):
        weight = 1.3 if day.weekday() >= 5 else 1.0
        n = int(self.rng.randint(22, 34) * weight)
        hours = [11, 12, 13, 13, 14, 16, 17, 18, 19, 19, 20, 20, 21, 22]
        stamps = sorted(self.aware(day, time(self.rng.choice(hours), self.rng.randint(0, 59))) for _ in range(n))
        for token, ts in enumerate(stamps, start=101):
            discount = self.rng.choice([10, 20]) if self.rng.random() < 0.05 else 0
            order = self.make_pos(discount)
            status = "COMPLETED"
            if self.rng.random() < 0.04:
                status = "CANCELLED"
            self.stamp(order, ts, status, day, token, self.rng.randint(5, 13))
            if discount:
                self.audit(self.cashier, "DISCOUNT", order, "₹0", f"₹{discount}", "Regular customer (approved by owner)", ts)
            if status == "CANCELLED":
                Order.objects.filter(pk=order.pk).update(cancelled_at=ts + timedelta(minutes=2), cancel_reason="Customer left")
                self.audit(self.cashier, "BILL_EDIT", order, f"COMPLETED · PAID · ₹{order.total}", "CANCELLED", "Customer left (approved by owner)", ts + timedelta(minutes=2))

    # ---------------------------------------------------------------- today
    def today(self, today):
        now = timezone.localtime()
        start = max(self.aware(today, time(0, 5)), now - timedelta(hours=8))
        done_n = 22
        span = (now - timedelta(minutes=25) - start).total_seconds()
        done_times = sorted(start + timedelta(seconds=self.rng.uniform(0, max(span, 60))) for _ in range(done_n))
        plan = [(t, "COMPLETED") for t in done_times]
        plan += [(now - timedelta(minutes=m), s) for m, s in
                 [(22, "READY"), (17, "READY"), (13, "READY"), (12, "PREPARING"), (9, "PREPARING"), (6, "PREPARING"),
                  (4, "PENDING"), (2, "PENDING"), (1, "PENDING")]]
        for i, (ts, status) in enumerate(plan):
            discount = self.rng.choice([10, 20, 30]) if status == "COMPLETED" and self.rng.random() < 0.1 else 0
            if status == "COMPLETED" and i in (5, 14):                    # two cancelled KOTs
                order = self.make_pos()
                self.stamp(order, ts, "CANCELLED")
                Order.objects.filter(pk=order.pk).update(cancelled_at=ts + timedelta(minutes=3), cancel_reason="Customer changed mind")
                self.audit(self.cashier, "KOT_CANCEL", order, f"PENDING · PAID · ₹{order.total}", "CANCELLED", "Customer changed mind (approved by owner)", ts + timedelta(minutes=3))
                continue
            order = self.make_pos(discount)
            self.stamp(order, ts, status, minutes_to_ready=self.rng.randint(6, 12))
            if discount:
                self.audit(self.cashier, "DISCOUNT", order, "₹0", f"₹{discount}", "Regular customer (approved by owner)", ts)
            if status in ("PENDING", "PREPARING", "READY") and self.rng.random() < 0.0:
                pass
        # QR orders: two waiting on payment, one being cooked, one paid at counter
        for minutes, status, intent, paid in [(5, "PENDING", "UPI", False), (3, "PENDING", "COUNTER", False),
                                              (8, "PREPARING", "UPI", True), (30, "COMPLETED", "COUNTER", True)]:
            ts = now - timedelta(minutes=minutes)
            phone = "98" + "".join(str(self.rng.randint(0, 9)) for _ in range(8))
            order, _ = services.create_order(items=self.basket(), source="QR", phone=phone, opt_in=self.rng.random() < 0.7, pay_intent=intent)
            if paid:
                services.mark_paid(order, order.total if intent == "COUNTER" else 0, 0 if intent == "COUNTER" else order.total)
            self.stamp(order, ts, status)
        # one voided paid bill + one wrong-PIN attempt, so the owner dashboard has alerts
        order = self.make_pos()
        self.stamp(order, now - timedelta(minutes=40), "CANCELLED")
        Order.objects.filter(pk=order.pk).update(cancelled_at=now - timedelta(minutes=38), cancel_reason="Wrong item rung")
        self.audit(self.cashier, "BILL_EDIT", order, f"COMPLETED · PAID · ₹{order.total}", "CANCELLED", "Wrong item rung (approved by owner)", now - timedelta(minutes=38))
        self.audit(self.cashier, "PIN_FAIL", None, "", "", "Wrong owner PIN entered", now - timedelta(minutes=55))
        # customers: friendly names for the opted-in list
        for c, name in zip(Customer.objects.all(), NAMES):
            c.name = name; c.save(update_fields=["name"])
