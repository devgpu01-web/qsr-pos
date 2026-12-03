# Selling & supporting this software

## How licensing works (offline, hardware-locked)
1. Customer installs the app and starts it (`start.bat` / `start.sh`). It runs a **14-day free trial**.
2. They open **/activate/** (or Owner → System) and send you the **Machine ID** (e.g. `3F9A-12BC-77D0-AE41`).
3. You run `python vendor.py issue --machine <ID> --customer "Name" --shop "Shop" --expires 2027-12-31 --updates-until 2027-12-31` and send back the one-line key (`QSR1.…`).
4. They paste it. It only works on that computer. No internet or server needed, so it fits offline shops.

Per-customer options on every key: **expiry** (annual subscription) or perpetual, **updates-until** (sell yearly update plans), and **features** (`inventory`, `qr_menu`) so you can sell Basic / Pro tiers.
If the customer's PC dies, issue a new key for the new Machine ID (keep your ledger: `issued_licenses.csv`).

## Selling with hardware (tablet / mini-PC bundle)
Install, note the Machine ID, issue the key, and ship the device activated. If you replace the device, issue a fresh key.

## Shipping
- `python vendor.py package --app qsr_pos --out customer.zip` makes a clean copy with your public key embedded (no keys, databases or dev files).
- Customer data lives in `~/.qsrpos` (database, backups, secret key), so updates never touch sales data.
- Updates: `python vendor.py update --app qsr_pos --version 1.1.0 --out qsr-1.1.0.qsrupdate`. Customer runs `python manage.py apply_update qsr-1.1.0.qsrupdate`. It checks your signature, every file hash and the customer's update period, backs up the database and old files, migrates, then asks for a restart.
- Update file only covers customers whose `updates-until` is on or after the release date.

## Be realistic about protection
- This stops casual copying and key sharing. It is **not** unbreakable: Python and JavaScript ship as readable source, so a skilled person can remove the checks.
- To raise the bar: build with **Nuitka** or **PyArmor** before shipping, keep the keys secret, and put the rules in a **written license agreement (EULA)** the customer accepts. Have a lawyer review it.
- A license can't be revoked offline. Use short renewable terms (yearly) as your lever. An optional online "check-in" can be added later if you want revocation.
- **Guard `vendor_keys/private_key.pem`.** Back it up offline. If it leaks, anyone can issue licenses; if lost, you can't. Never include it or `vendor.py` in anything you send.
- After `vendor.py init` do not re-run with `--force`: every issued license would stop working.

## Before the first sale checklist
- [ ] `vendor.py init` done and private key backed up (2 places)
- [ ] Set shop name, GSTIN, FSSAI, UPI ID in Admin → Shop settings
- [ ] Change the admin URL: `DJANGO_ADMIN_URL=manage-xyz/`
- [ ] Test activation on a second computer (expect "different computer" error with a copied key)
- [ ] Test a backup restore (copy a backup over `~/.qsrpos/db.sqlite3`)
- [ ] Tablets on the shop Wi-Fi: Bluetooth printing and offline mode need HTTPS. Easiest: install Caddy on the shop PC with a local certificate, or use the PC's own browser for the counter.
- [ ] Write your support policy and refund terms; price in INR per shop per year plus optional setup fee.
