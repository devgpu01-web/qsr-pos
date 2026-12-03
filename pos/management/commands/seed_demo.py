import secrets

from django.core.management import call_command
from django.core.management.base import BaseCommand

from decimal import Decimal

from pos.models import (Category, Material, MenuItem, Modifier, ModifierRecipeLine, RecipeLine, ShopSettings,
                        StockMovement, User)


class Command(BaseCommand):
    help = "Create demo shop, menu and three staff logins with RANDOM passwords (printed once)."

    def handle(self, *args, **opts):
        shop = ShopSettings.load()
        if shop.name == "My Food Counter":
            shop.name, shop.address = "Burger Barn", "Shop 4, Station Road, Ahmedabad"
            shop.phone, shop.gstin, shop.fssai = "9876543210", "24ABCDE1234F1Z5", "10724012000123"
            shop.upi_id, shop.whatsapp_number = "burgerbarn@upi", "9876543210"
            shop.save()

        if not Category.objects.exists():
            cats = {n: Category.objects.create(name=n, sort_order=i) for i, n in
                    enumerate(["Burgers", "Fries & Sides", "Wraps", "Drinks", "Combos"])}
            menu = [
                ("Burgers", "Aloo Tikki Burger", 79, True), ("Burgers", "Paneer Crunch Burger", 119, True),
                ("Burgers", "Classic Chicken Burger", 139, False), ("Burgers", "Double Patty Zinger", 189, False),
                ("Fries & Sides", "Salted Fries", 69, True), ("Fries & Sides", "Peri-Peri Fries", 89, True),
                ("Fries & Sides", "Chicken Nuggets (6)", 129, False),
                ("Wraps", "Veg Cheese Wrap", 99, True), ("Wraps", "Chicken Tikka Wrap", 129, False),
                ("Drinks", "Coke", 40, True), ("Drinks", "Cold Coffee", 79, True), ("Drinks", "Masala Lemonade", 49, True),
                ("Combos", "Burger + Fries + Coke", 199, True), ("Combos", "Wrap + Fries + Coke", 189, True),
            ]
            items = {}
            for i, (c, n, p, v) in enumerate(menu):
                items[n] = MenuItem.objects.create(category=cats[c], name=n, price=p, is_veg=v, sort_order=i)
            burgers = [m for n, m in items.items() if "Burger" in n and "+" not in n] + [items["Double Patty Zinger"]]
            wraps = [items["Veg Cheese Wrap"], items["Chicken Tikka Wrap"]]
            fries = [items["Salted Fries"], items["Peri-Peri Fries"]]
            for name, price, targets in [
                ("Extra Cheese", 30, burgers + wraps), ("No Onion", 0, burgers + wraps),
                ("Peri-Peri", 15, burgers + fries), ("Fries + Coke Combo", 79, burgers + wraps),
                ("Less Spicy", 0, burgers + wraps),
            ]:
                Modifier.objects.create(name=name, price=price).items.set(targets)

        creds = []
        for username, role in (("owner", "OWNER"), ("cashier", "CASHIER"), ("kitchen", "KITCHEN")):
            if not User.objects.filter(username=username).exists():
                pw = secrets.token_urlsafe(9)
                u = User(username=username, role=role)
                u.set_password(pw)
                if role == "OWNER":
                    pin = f"{secrets.randbelow(9000) + 1000}"
                    u.set_owner_pin(pin)
                    creds.append(f"  owner PIN  : {pin}   (needed for discounts & cancellations)")
                u.save()
                creds.append(f"  {username:<10} : {pw}")
        call_command("seed_orders", past_only=True)          # history first (no stock deducted)
        fresh_inventory = not Material.objects.exists()
        if fresh_inventory:
            self.seed_inventory()
        call_command("seed_orders", today_only=True)         # today's rush (deducts stock)
        if fresh_inventory:
            self.make_some_low()

        if creds:
            self.stdout.write(self.style.WARNING("\nSAVE THESE NOW — they are shown only once:\n" + "\n".join(creds) + "\n"))
        else:
            self.stdout.write("Demo users already exist; nothing changed. Use `manage.py changepassword <user>` to reset.")
        self.stdout.write(self.style.SUCCESS("Demo data ready."))

    def seed_inventory(self):
        # name: (unit, opening stock, alert level)
        mats = {
            "Burger bun": ("pcs", 120, 30), "Aloo tikki patty": ("pcs", 80, 20), "Chicken patty": ("pcs", 60, 15),
            "Paneer": ("g", 4000, 1000), "Cheese slice": ("pcs", 150, 40), "Potatoes": ("g", 20000, 5000),
            "Frying oil": ("ml", 15000, 4000), "Peri-peri mix": ("g", 1500, 300), "Wrap roti": ("pcs", 70, 20),
            "Chicken tikka": ("g", 5000, 1200), "Coke (bottle)": ("pcs", 96, 24), "Coffee mix": ("g", 2000, 500),
            "Milk": ("ml", 10000, 3000), "Lemon": ("pcs", 60, 15), "Chicken nuggets": ("pcs", 120, 30),
        }
        M = {}
        for name, (unit, opening, low) in mats.items():
            M[name] = Material.objects.create(name=name, unit=unit, low_level=low)
            StockMovement.objects.create(material=M[name], kind="PURCHASE", qty=opening, balance_after=opening,
                                         username="seed", note="Opening stock")
            Material.objects.filter(pk=M[name].pk).update(stock=opening)
        recipes = {
            "Aloo Tikki Burger": [("Burger bun", 1), ("Aloo tikki patty", 1), ("Frying oil", 15)],
            "Paneer Crunch Burger": [("Burger bun", 1), ("Paneer", 80), ("Frying oil", 20)],
            "Classic Chicken Burger": [("Burger bun", 1), ("Chicken patty", 1), ("Frying oil", 15)],
            "Double Patty Zinger": [("Burger bun", 1), ("Chicken patty", 2), ("Cheese slice", 1), ("Frying oil", 25)],
            "Salted Fries": [("Potatoes", 150), ("Frying oil", 40)],
            "Peri-Peri Fries": [("Potatoes", 150), ("Frying oil", 40), ("Peri-peri mix", 8)],
            "Chicken Nuggets (6)": [("Chicken nuggets", 6), ("Frying oil", 30)],
            "Veg Cheese Wrap": [("Wrap roti", 1), ("Paneer", 60), ("Cheese slice", 1)],
            "Chicken Tikka Wrap": [("Wrap roti", 1), ("Chicken tikka", 90)],
            "Coke": [("Coke (bottle)", 1)], "Cold Coffee": [("Coffee mix", 20), ("Milk", 200)],
            "Masala Lemonade": [("Lemon", 1)],
            "Burger + Fries + Coke": [("Burger bun", 1), ("Aloo tikki patty", 1), ("Potatoes", 150), ("Frying oil", 55), ("Coke (bottle)", 1)],
            "Wrap + Fries + Coke": [("Wrap roti", 1), ("Paneer", 60), ("Potatoes", 150), ("Frying oil", 40), ("Coke (bottle)", 1)],
        }
        for item_name, lines in recipes.items():
            item = MenuItem.objects.filter(name=item_name).first()
            for mat, qty in lines if item else []:
                RecipeLine.objects.create(menu_item=item, material=M[mat], qty=Decimal(qty))
        mod_recipes = {"Extra Cheese": [("Cheese slice", 1)], "Peri-Peri": [("Peri-peri mix", 5)],
                       "Fries + Coke Combo": [("Potatoes", 150), ("Frying oil", 40), ("Coke (bottle)", 1)]}
        for mod_name, lines in mod_recipes.items():
            mod = Modifier.objects.filter(name=mod_name).first()
            for mat, qty in lines if mod else []:
                ModifierRecipeLine.objects.create(modifier=mod, material=M[mat], qty=Decimal(qty))
        self.stdout.write("Raw materials and recipes created.")

    def make_some_low(self):
        """Leave a couple of materials low/out so the Restock banner and auto-86 are visible."""
        from pos import services
        for name, left in (("Cheese slice", 12), ("Lemon", 0)):
            m = Material.objects.filter(name=name).first()
            if m:
                services.move_stock(m, left - m.stock, StockMovement.Kind.ADJUST, None, "Demo: stock count")
                services.sync_availability([m.pk])
