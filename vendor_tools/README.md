# Vendor tools — KEEP PRIVATE

Needs Python 3.10+ and `pip install cryptography`.

```
python vendor.py init    --app ../qsr_pos        # once: creates vendor_keys/ and embeds your public key in the app
python vendor.py package --app ../qsr_pos --out customer-1.0.0.zip
python vendor.py issue   --machine 3F9A-12BC-77D0-AE41 --customer "Ravi" --shop "Burger Barn" --expires 2027-12-31 --updates-until 2027-12-31
python vendor.py update  --app ../qsr_pos --version 1.1.0 --out qsr-1.1.0.qsrupdate --notes "Fixes"
python vendor.py list
```
Back up `vendor_keys/private_key.pem` in two safe places and never send this folder to customers.
Full process: see SELLING.md inside the app folder.
