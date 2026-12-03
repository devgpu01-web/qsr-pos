# Offline-First Fast Food POS & KDS (Django 5.2 LTS)

Counter POS, kitchen display, TV token board, QR ordering, owner anti-theft dashboard.
SQLite, HTMX, compiled Tailwind (no CDN), PWA with service worker + IndexedDB queue.

## Run it
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo      # demo menu, raw materials, a week of orders + today's rush, 3 logins (random passwords printed once) + owner PIN
python manage.py runserver
```
Open `/` and sign in. Screens: `/pos/` `/kds/` `/orders/` `/menu/` `/owner/` · public: `/order/` (QR menu) `/tv-tokens/` (TV).
Print the QR code for `https://your-host/order/` and stick it on the counter.

Owner menu editor: **Menu → Edit menu** (or Owner → Edit menu) — add/edit items, prices, veg flag, categories, add-ons; every change is audit-logged.

Your real shop details (name, GSTIN, FSSAI, UPI ID, WhatsApp number, GST %) live in Admin → Shop settings (`/admin/`; create an admin with `createsuperuser`). Reset a PIN: `python manage.py set_owner_pin owner 1234`.

## Selling it (licensing, updates, backups)
Hardware-locked offline licensing, 14-day trial, signed updates, backups and a one-click launcher are built in. See **SELLING.md**; the key tools are in the separate `qsr_vendor_tools.zip` (vendor only). Customers run `start.bat` (Windows) or `./start.sh` (Mac/Linux). Owner → **System** shows the Machine ID, license, version, backups and update steps. Until you run `vendor.py init` this source runs as an unlicensed development build.

## Inventory (raw materials)
- **Stock** screen: every raw material with a level bar (In stock / Running low / Out). Tap **Add stock** when a delivery arrives (kg/L and quick +buttons; works offline and syncs). **Waste / count** corrects stock and needs the owner PIN for non-owners.
- **Recipes** (owner): say what one portion of each menu item, and each add-on (Extra Cheese, combos), uses. Every sale then deducts those amounts automatically; a cancelled order that hasn't started goes back on the shelf.
- When an ingredient can't make one more portion, the item is **auto-marked Out of stock** on the counter and QR menu, and comes back by itself after you add stock. The owner dashboard shows a Restock banner.
- Every change is in an append-only stock ledger (**Stock → History**). Raw material stock can't be edited in the admin, only through the Stock screen.

## Security built in
- Roles: CASHIER / KITCHEN / OWNER enforced server-side on every view and API.
- Discounts, KOT cancels and paid-bill voids need the Owner PIN, verified on the server (hashed, 5-strike lockout, wrong tries are logged). Owners signed in skip the PIN.
- `AuditLog` is append-only in Python AND via SQLite triggers; admin is read-only for orders and logs.
- Prices/totals/tax always computed server-side; Decimal money; idempotency keys stop duplicate bills on replay.
- CSRF everywhere, POST-only logout, strict CSP (no inline scripts, no external hosts), rate-limited login & QR ordering, secure cookies/HSTS when `DJANGO_DEBUG=0`.
- Per-install random dev secret key; production refuses to start without `DJANGO_SECRET_KEY`.

## Offline & printing
- Needs **HTTPS or localhost** for service worker + Web Bluetooth. For tablets on the shop LAN, put Caddy/nginx with a certificate in front (or use a tunnel).
- Open /pos/, /menu/, /orders/, /kds/ once online; after that billing works offline. Offline orders get their token when they sync (the header pill shows `Offline • N Queued`). Discounts are online-only (the PIN is never stored offline).
- Bluetooth ESC/POS works in Chrome/Edge on Android & desktop (not iOS Safari — it falls back to browser print at 58/80 mm).

## Production
```bash
export DJANGO_DEBUG=0 DJANGO_SECRET_KEY=... DJANGO_ALLOWED_HOSTS=pos.example.com DJANGO_CSRF_TRUSTED_ORIGINS=https://pos.example.com DJANGO_BEHIND_PROXY=1
python manage.py collectstatic --noinput && gunicorn config.wsgi
```
Back up `db.sqlite3` nightly. Note `manage.py flush` is blocked by the audit trigger (by design).

## Changing the UI
`npm install && npm run build` recompiles `static/css/app.css` from `assets/input.css` + `tailwind.config.js`.

## WhatsApp
`pos/whatsapp_service.py` uses free `wa.me` links (staff tap to send). Swap `WHATSAPP_PROVIDER` for a Cloud API class later.
