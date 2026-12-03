import json
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .models import (AuditLog, Category, ImmutableError, Material, MenuItem, Modifier, ModifierRecipeLine, Order, RecipeLine,
                     ShopSettings, StockMovement, User)


class Base(TestCase):
    def setUp(self):
        cache.clear()   # lockout / rate-limit counters live in the shared cache
        ShopSettings.load()
        cat = Category.objects.create(name="Burgers")
        self.burger = MenuItem.objects.create(category=cat, name="Burger", price=100)
        self.cheese = Modifier.objects.create(name="Extra Cheese", price=30)
        self.cheese.items.add(self.burger)
        self.owner = User.objects.create(username="o", role="OWNER"); self.owner.set_password("x" * 12); self.owner.set_owner_pin("4321"); self.owner.save()
        self.cashier = User.objects.create(username="c", role="CASHIER"); self.cashier.set_password("x" * 12); self.cashier.save()
        self.kitchen = User.objects.create(username="k", role="KITCHEN"); self.kitchen.save()

    def order(self, user=None, **extra):
        if user: self.client.force_login(user)
        body = {"items": [{"id": self.burger.id, "qty": 2, "modifiers": [self.cheese.id]}],
                "payments": [{"method": "CASH", "amount": "273"}], **extra}  # (100+30)*2=260 + 5% = 273
        return self.client.post(reverse("api_order"), json.dumps(body), content_type="application/json")


class OrderTests(Base):
    def test_server_prices_and_sequential_tokens(self):
        r = self.order(self.cashier).json()
        self.assertEqual((r["token"], r["receipt"]["total"]), (101, "273.00"))
        self.assertEqual(self.order().json()["token"], 102)

    def test_payments_must_match(self):
        self.client.force_login(self.cashier)
        r = self.client.post(reverse("api_order"), json.dumps({"items": [{"id": self.burger.id, "qty": 1}], "payments": [{"method": "CASH", "amount": "5"}]}), content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_idempotency(self):
        self.client.force_login(self.cashier)
        a = self.client.post(reverse("api_order"), json.dumps({"items": [{"id": self.burger.id, "qty": 1}], "payments": [{"method": "UPI", "amount": "105"}]}), content_type="application/json", headers={"Idempotency-Key": "abc-1"})
        b = self.client.post(reverse("api_order"), json.dumps({"items": [{"id": self.burger.id, "qty": 1}], "payments": [{"method": "UPI", "amount": "105"}]}), content_type="application/json", headers={"Idempotency-Key": "abc-1"})
        self.assertEqual(a.json()["order_id"], b.json()["order_id"]); self.assertEqual(Order.objects.count(), 1)

    def test_out_of_stock_blocked(self):
        MenuItem.objects.filter(pk=self.burger.pk).update(in_stock=False)
        self.assertEqual(self.order(self.cashier).status_code, 400)


class SecurityTests(Base):
    def test_discount_needs_owner_pin(self):
        r = self.order(self.cashier, discount="10", discount_reason="regular", payments=[{"method": "CASH", "amount": "262.50"}])
        self.assertEqual(r.status_code, 403)
        ok = self.order(self.cashier, discount="10", discount_reason="regular", owner_pin="4321", payments=[{"method": "CASH", "amount": "263"}])
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertTrue(AuditLog.objects.filter(action="DISCOUNT").exists())
        self.assertTrue(AuditLog.objects.filter(action="PIN_FAIL").exists())

    def test_pin_lockout(self):
        for _ in range(5): self.order(self.cashier, discount="10", discount_reason="x y z", owner_pin="0000")
        r = self.order(self.cashier, discount="10", discount_reason="x y z", owner_pin="4321")
        self.assertEqual(r.status_code, 403)

    def test_cancel_requires_pin_and_logs(self):
        oid = self.order(self.cashier).json()["order_id"]; url = reverse("order_action", args=[oid])
        bad = self.client.post(url, json.dumps({"action": "cancel", "reason": "mistake"}), content_type="application/json")
        self.assertEqual(bad.status_code, 403)
        good = self.client.post(url, json.dumps({"action": "cancel", "reason": "mistake", "pin": "4321"}), content_type="application/json")
        self.assertEqual(good.status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action="BILL_EDIT").count(), 1)

    def test_kitchen_cannot_bill(self):
        self.assertEqual(self.order(self.kitchen).status_code, 403)

    def test_audit_log_immutable(self):
        e = AuditLog.objects.create(username="x", action="STOCK")
        with self.assertRaises(ImmutableError): e.save()
        with self.assertRaises(ImmutableError): AuditLog.objects.all().update(reason="x")
        with self.assertRaises(ImmutableError): e.delete()

    def test_logout_is_post_only(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)


class ScreenTests(Base):
    def test_screens_render(self):
        self.client.force_login(self.owner)
        for n in ("pos", "kds", "kds_board", "orders", "orders_list", "menu", "owner", "tv", "tv_board", "qr_menu", "api_catalog", "manifest", "offline", "sw"):
            self.assertEqual(self.client.get(reverse(n)).status_code, 200, n)

    def test_qr_flow_and_kds(self):
        self.client.logout()
        r = self.client.post(reverse("qr_place"), json.dumps({"items": [{"id": self.burger.id, "qty": 1}], "phone": "98765 43210", "pay": "UPI", "opt_in": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.client.get(r.json()["track_url"]).status_code, 200)
        o = Order.objects.get(); self.client.force_login(self.kitchen)
        self.client.post(reverse("kds_advance", args=[o.pk]), {"from": "PENDING"}); o.refresh_from_db()
        self.assertEqual(o.status, "PREPARING")
        self.client.post(reverse("kds_advance", args=[o.pk]), {"from": "PENDING"}); o.refresh_from_db()   # stale tap ignored
        self.assertEqual(o.status, "PREPARING")
        self.client.post(reverse("kds_advance", args=[o.pk]), {"from": "PREPARING"})
        self.assertIn("#%d" % o.token_number, self.client.get(reverse("tv_board")).content.decode())

    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get(reverse("pos")).status_code, 302)


class InventoryTests(Base):
    def setUp(self):
        super().setUp()
        self.cheese_m = Material.objects.create(name="Cheese", unit="pcs", stock=5, low_level=2)
        self.bun = Material.objects.create(name="Bun", unit="pcs", stock=3, low_level=1)
        RecipeLine.objects.create(menu_item=self.burger, material=self.bun, qty=1)
        ModifierRecipeLine.objects.create(modifier=self.cheese, material=self.cheese_m, qty=1)

    def test_sale_deducts_item_and_addon_stock(self):
        self.order(self.cashier)   # 2 burgers, each with extra cheese
        self.bun.refresh_from_db(); self.cheese_m.refresh_from_db()
        self.assertEqual((self.bun.stock, self.cheese_m.stock), (Decimal("1"), Decimal("3")))
        self.assertEqual(StockMovement.objects.filter(kind="SALE").count(), 2)

    def test_auto_86_and_restock_restores(self):
        self.order(self.cashier); self.order(); self.burger.refresh_from_db()   # 4 buns needed, only 3 -> ran out
        self.assertFalse(self.burger.in_stock); self.assertTrue(self.burger.auto_86)
        r = self.client.post(reverse("api_stock_move", args=[self.bun.pk]), json.dumps({"kind": "purchase", "qty": "50"}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content); self.burger.refresh_from_db()
        self.assertTrue(self.burger.in_stock)

    def test_cancel_before_prep_returns_stock(self):
        oid = self.order(self.cashier).json()["order_id"]
        self.client.post(reverse("order_action", args=[oid]), json.dumps({"action": "cancel", "reason": "oops", "pin": "4321"}), content_type="application/json")
        self.bun.refresh_from_db(); self.assertEqual(self.bun.stock, Decimal("3"))

    def test_waste_needs_pin_and_is_audited(self):
        self.client.force_login(self.cashier); url = reverse("api_stock_move", args=[self.bun.pk])
        no = self.client.post(url, json.dumps({"kind": "waste", "qty": "1", "note": "dropped"}), content_type="application/json")
        self.assertEqual(no.status_code, 403)
        ok = self.client.post(url, json.dumps({"kind": "waste", "qty": "1", "note": "dropped", "pin": "4321"}), content_type="application/json")
        self.assertEqual(ok.status_code, 200); self.assertTrue(AuditLog.objects.filter(action="STOCK_ADJ").exists())

    def test_purchase_idempotent_and_ledger_immutable(self):
        self.client.force_login(self.kitchen); url = reverse("api_stock_move", args=[self.bun.pk])
        for _ in range(2): self.client.post(url, json.dumps({"kind": "purchase", "qty": "10"}), content_type="application/json", headers={"Idempotency-Key": "k1"})
        self.bun.refresh_from_db(); self.assertEqual(self.bun.stock, Decimal("13"))
        with self.assertRaises(ImmutableError): StockMovement.objects.all().update(note="x")

    def test_inventory_screens(self):
        self.client.force_login(self.owner)
        for n in ("inventory", "inventory_history", "recipes"): self.assertEqual(self.client.get(reverse(n)).status_code, 200, n)
        self.client.force_login(self.cashier); self.assertEqual(self.client.get(reverse("recipes")).status_code, 403)


class MenuEditorTests(Base):
    def post(self, name, body):
        return self.client.post(reverse(name), json.dumps(body), content_type="application/json")

    def test_owner_edits_menu_and_it_goes_live(self):
        self.client.force_login(self.owner)
        r = self.post("api_menu_item", {"id": self.burger.id, "name": "Burger XL", "price": "120", "category": self.burger.category_id,
                                       "is_veg": False, "is_active": True, "modifiers": [self.cheese.id]})
        self.assertEqual(r.status_code, 200, r.content)
        self.burger.refresh_from_db(); self.assertEqual((self.burger.name, self.burger.price, self.burger.is_veg), ("Burger XL", Decimal("120"), False))
        new = self.post("api_menu_item", {"name": "Fries", "price": "60", "category": self.burger.category_id, "is_veg": True, "is_active": True})
        self.assertEqual(new.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="MENU_EDIT").count() >= 2)
        names = [i["name"] for i in self.client.get(reverse("api_catalog")).json()["items"]]
        self.assertIn("Fries", names)
        self.post("api_menu_item", {"id": self.burger.id, "name": "Burger XL", "price": "120", "category": self.burger.category_id, "is_active": False})
        self.assertNotIn("Burger XL", [i["name"] for i in self.client.get(reverse("api_catalog")).json()["items"]])

    def test_validation_and_roles(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.post("api_menu_item", {"name": "X", "price": "-5", "category": self.burger.category_id}).status_code, 400)
        self.assertEqual(self.post("api_menu_modifier", {"name": "Extra Sauce", "price": "10"}).status_code, 200)
        self.assertEqual(self.post("api_menu_category", {"name": "Desserts"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("menu_manage")).status_code, 200)
        self.client.force_login(self.cashier)
        self.assertEqual(self.post("api_menu_item", {"name": "Hack", "price": "1", "category": self.burger.category_id}).status_code, 403)
        self.assertEqual(self.client.get(reverse("menu_manage")).status_code, 403)


# ---------------------------------------------------------------- licensing
import base64 as _b64
import hashlib as _hl
import os as _os
import tempfile as _tf
import zipfile as _zf
from datetime import date as _date, timedelta as _td
from unittest import mock

from cryptography.hazmat.primitives import serialization as _ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone as _tz

from . import license_pubkey, licensing
from .models import LicenseState

PRIV = Ed25519PrivateKey.generate()
PUB = _b64.b64encode(PRIV.public_key().public_bytes(_ser.Encoding.Raw, _ser.PublicFormat.Raw)).decode()


def make_key(machine, **over):
    import json
    p = {"product": "qsr-pos", "customer": "Ravi", "machine": machine, "features": ["inventory", "qr_menu"], "expires": None, "updates_until": None, **over}
    raw = json.dumps(p, sort_keys=True, separators=(",", ":")).encode()
    b = lambda x: _b64.urlsafe_b64encode(x).rstrip(b"=").decode()
    return f"QSR1.{b(raw)}.{b(PRIV.sign(raw))}"


class LicenseTests(Base):
    def setUp(self):
        super().setUp()
        self.tmp = _tf.mkdtemp()
        self.patches = [mock.patch.object(license_pubkey, "PUBLIC_KEY_B64", PUB),
                        mock.patch.object(licensing, "_raw_machine_id", return_value="TEST-MACHINE"),
                        mock.patch.dict(_os.environ, {"QSR_DATA_DIR": self.tmp})]
        for p in self.patches: p.start()
        licensing.invalidate(); self.mid = licensing.machine_id()

    def tearDown(self):
        for p in self.patches: p.stop()
        licensing.invalidate()

    def age_trial(self, days):
        LicenseState.objects.update_or_create(pk=1, defaults={"trial_started": _tz.now() - _td(days=days), "last_seen": _tz.now()})
        _os.path.exists(self.tmp + "/state.json") and _os.remove(self.tmp + "/state.json"); licensing.invalidate()

    def test_fresh_install_gets_trial(self):
        s = licensing.current_status(); self.assertEqual((s.kind, s.ok, s.days_left), ("trial", True, 14))

    def test_expired_trial_locks_app_but_not_activation(self):
        self.age_trial(20); self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("pos")).status_code, 302)
        self.assertEqual(self.client.get(reverse("activate")).status_code, 200)
        r = self.client.post(reverse("api_order"), "{}", content_type="application/json")
        self.assertEqual(r.status_code, 402)

    def test_deleting_db_does_not_reset_trial(self):
        self.age_trial(20); licensing.current_status()          # writes signed state file
        LicenseState.objects.all().delete(); licensing.invalidate()
        _os.path.exists(self.tmp + "/state.json") or self.fail("state file missing")
        self.assertFalse(licensing.current_status().ok)

    def test_valid_license_activates(self):
        self.age_trial(20)
        r = self.client.post(reverse("activate"), {"license": make_key(self.mid)})
        self.assertEqual(r.status_code, 302); s = licensing.current_status()
        self.assertEqual((s.kind, s.ok), ("licensed", True)); self.assertIn("inventory", s.features)

    def test_rejects_wrong_machine_tampered_and_expired(self):
        for key, word in ((make_key("AAAA-BBBB-CCCC-DDDD"), "different computer"),
                          (make_key(self.mid, expires=(_date.today() - _td(days=1)).isoformat()), "expired"),
                          (make_key(self.mid)[:-4] + "AAAA", "genuine"), ("hello", "doesn’t look")):
            r = self.client.post(reverse("activate"), {"license": key}); self.assertEqual(r.status_code, 400)
            self.assertIn(word, r.content.decode())

    def test_clock_rollback_does_not_extend_expiry(self):
        LicenseState.objects.update_or_create(pk=1, defaults={"trial_started": _tz.now() - _td(days=30), "last_seen": _tz.now() + _td(days=2)})
        _os.path.exists(self.tmp + "/state.json") and _os.remove(self.tmp + "/state.json"); licensing.invalidate()
        self.assertFalse(licensing.current_status().ok)

    def test_feature_gating(self):
        licensing.install_license(make_key(self.mid, features=["qr_menu"]))
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("inventory")).status_code, 403)
        self.assertEqual(self.client.get(reverse("pos")).status_code, 200)

    def test_older_license_cannot_replace_longer_one(self):
        licensing.install_license(make_key(self.mid, expires=(_date.today() + _td(days=300)).isoformat()))
        with self.assertRaises(licensing.LicenseError): licensing.install_license(make_key(self.mid, expires=(_date.today() + _td(days=5)).isoformat()))

    def test_system_page_and_backup(self):
        self.client.force_login(self.owner)
        self.assertIn(self.mid, self.client.get(reverse("system")).content.decode())
        self.client.force_login(self.cashier); self.assertEqual(self.client.get(reverse("system")).status_code, 403)


class UpdateTests(Base):
    def build(self, version="1.1.0", tamper=False, released=None, priv=PRIV):
        import json
        files = {"pos/newfile.py": b"X = 1\n", "config/version.py": f'VERSION = "{version}"\nRELEASED = "x"\n'.encode()}
        man = json.dumps({"product": "qsr-pos", "version": version, "released": released or _date.today().isoformat(), "min_from": "1.0.0",
                          "files": {k: _hl.sha256(v).hexdigest() for k, v in files.items()}}, sort_keys=True).encode()
        path = _os.path.join(_tf.mkdtemp(), "u.qsrupdate")
        with _zf.ZipFile(path, "w") as z:
            z.writestr("manifest.json", man); z.writestr("manifest.sig", _b64.b64encode(priv.sign(man)))
            for k, v in files.items(): z.writestr("app/" + k, b"evil" if tamper and k == "pos/newfile.py" else v)
        return path

    def setUp(self):
        super().setUp(); self.p = mock.patch.object(license_pubkey, "PUBLIC_KEY_B64", PUB); self.p.start(); licensing.invalidate()
        self.target = _tf.mkdtemp()

    def tearDown(self):
        self.p.stop(); licensing.invalidate()

    def run_update(self, path):
        call_command("apply_update", path, target=self.target, skip_migrate=True)

    def test_good_update_applies(self):
        self.run_update(self.build()); self.assertEqual(open(self.target + "/pos/newfile.py").read(), "X = 1\n")

    def test_rejects_forged_tampered_and_old(self):
        with self.assertRaises(CommandError): self.run_update(self.build(priv=Ed25519PrivateKey.generate()))
        with self.assertRaises(CommandError): self.run_update(self.build(tamper=True))
        with self.assertRaises(CommandError): self.run_update(self.build(version="0.9.0"))
        self.assertFalse(_os.path.exists(self.target + "/pos/newfile.py"))

    def test_update_period_enforced(self):
        with mock.patch.object(licensing, "_raw_machine_id", return_value="T"), mock.patch.dict(_os.environ, {"QSR_DATA_DIR": _tf.mkdtemp()}):
            licensing.invalidate(); mid = licensing.machine_id()
            licensing.install_license(make_key(mid, updates_until=(_date.today() - _td(days=10)).isoformat()))
            with self.assertRaises(CommandError): self.run_update(self.build())


class SetupTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_first_run_setup_flow(self):
        self.assertRedirects(self.client.get("/"), reverse("setup"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("login")), reverse("setup"), fetch_redirect_response=False)
        bad = self.client.post(reverse("setup"), {"username": "ravi", "password": "short", "password2": "short", "pin": "12"})
        self.assertContains(bad, "PIN"); self.assertEqual(User.objects.count(), 0)
        ok = self.client.post(reverse("setup"), {"username": "ravi", "password": "Tr1cky-Passw0rd!", "password2": "Tr1cky-Passw0rd!",
                                                 "pin": "4321", "shop": "Burger Barn", "gstin": "24ABCDE1234F1Z5", "whatsapp": "98765 43210"})
        self.assertRedirects(ok, "/", fetch_redirect_response=False)
        u = User.objects.get(); self.assertEqual((u.role, u.is_superuser, u.check_owner_pin("4321")), ("OWNER", True, True))
        self.assertEqual(ShopSettings.load().name, "Burger Barn")
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("setup")), reverse("login"), fetch_redirect_response=False)   # can't be re-used
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)


class OutdatedLicenseTests(LicenseTests):
    def test_build_newer_than_update_period_is_blocked_until_renewed(self):
        licensing.install_license(make_key(self.mid, updates_until="2020-01-01"))
        s = licensing.current_status(); self.assertEqual((s.kind, s.ok), ("outdated", False))
        self.assertEqual(self.client.get(reverse("pos")).status_code, 302)
        licensing.install_license(make_key(self.mid, updates_until="2099-01-01")); licensing.invalidate()
        self.assertEqual(licensing.current_status().kind, "licensed")
