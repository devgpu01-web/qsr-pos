# Build the .exe on GitHub, sell it, activate customers

(Windows PowerShell commands. Replace YOURNAME / paths with yours.)

## A. One-time setup on YOUR computer
1. Install **Python 3.12** (python.org, tick "Add to PATH") and **Git** (git-scm.com).
2. Unzip both zips:
```powershell
mkdir C:\work
Expand-Archive $HOME\Downloads\qsr_pos.zip -DestinationPath C:\work
Expand-Archive $HOME\Downloads\qsr_vendor_tools.zip -DestinationPath C:\work
```
3. Create your signing keys and lock them into the app (do this ONCE):
```powershell
cd C:\work\vendor_tools
py -m pip install cryptography
py vendor.py init --app ..\qsr_pos
```
Press Enter at the passphrase question (or type one). **Back up** `vendor_keys\private_key.pem` (USB + password manager). Never upload `vendor_tools` to GitHub.

## B. Put the app on GitHub (private repo) and build the .exe
1. github.com -> **New repository** -> name `qsr-pos` -> **Private** -> Create.
2. Push the app:
```powershell
cd C:\work\qsr_pos
git init -b main
git add .
git commit -m "QSR POS 1.0.0"
git remote add origin https://github.com/YOURNAME/qsr-pos.git
git push -u origin main
```
3. On GitHub: **Actions** tab -> **Build Windows EXE** -> **Run workflow** -> version `1.0.0` -> Run. Wait ~6-10 minutes (green tick).
4. Open the finished run -> **Artifacts** -> download `QSR-POS-1.0.0-windows` -> unzip -> **QSR-POS.exe** is your product.

Alternative (also makes a Release page with the exe): `git tag v1.0.0` then `git push origin v1.0.0`.

## C. Customer gets the exe
Send QSR-POS.exe (WhatsApp/Drive/USB). The customer:
1. Double-clicks it. Windows may say "Windows protected your PC" -> **More info -> Run anyway** (unsigned exe, see notes). Allow the firewall prompt for **Private networks**.
2. A black window opens and shows **Machine ID: 3F9A-12BC-77D0-AE41**; the browser opens too. They create the owner login on the setup page.
3. To send you the ID, any one of: copy it from the black window; **License & Machine ID** link on the login page -> Copy; or in Command Prompt: `QSR-POS.exe --machine-id`.

## D. You issue a lifetime key
```powershell
cd C:\work\vendor_tools
py vendor.py issue --machine 3F9A-12BC-77D0-AE41 --customer "Ravi Kumar" --shop "Burger Barn" --expires perpetual --updates-until perpetual
```
Copy the long line starting `QSR1.` and send it. Customer opens **License & Machine ID** (or Owner -> System), pastes it, **Activate**. Owner -> System now says Active.

Other examples:
```powershell
# lifetime, but free updates only until end of 2027 (new builds after that need a renewal key)
py vendor.py issue --machine 3F9A-12BC-77D0-AE41 --customer "Ravi Kumar" --shop "Burger Barn" --expires perpetual --updates-until 2027-12-31
# yearly subscription
py vendor.py issue --machine 3F9A-12BC-77D0-AE41 --customer "Ravi Kumar" --expires 2027-12-31 --updates-until 2027-12-31
# cheaper plan without raw-material inventory
py vendor.py issue --machine 3F9A-12BC-77D0-AE41 --customer "Ravi Kumar" --expires perpetual --features qr_menu
py vendor.py list                       # everything you have issued
py vendor.py verify "QSR1...."          # inspect a key
```

## E. Releasing a new version
Change code -> commit -> `git tag v1.1.0` -> `git push origin main --tags`. Send the new QSR-POS.exe; the customer just replaces the old file. Data lives in `C:\Users\<name>\.qsrpos` and is untouched. A lifetime customer whose `--updates-until` date is before the build date can't run the new exe (they keep their old one until you issue a renewal key).

## F. Moving a customer to a new PC
Ask for the new Machine ID, issue a new key, copy their `.qsrpos` folder (data) to the new PC.

## Notes
- Unsigned exes trigger Windows SmartScreen and sometimes antivirus warnings. A code-signing certificate fixes it (paid). Until then tell customers to click More info -> Run anyway.
- Tablets/phones use the printed Wi-Fi address (e.g. http://192.168.1.20:8000). Bluetooth printing and offline mode on tablets need HTTPS; the PC's own browser works as-is.
- Protection is a deterrent, not unbreakable (see SELLING.md).
