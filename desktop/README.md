# Horilla HR — Windows 64-bit Desktop & 30-Day Trial

## 1. Generate Your Signing Keys (One-Time, Keep Private Key Secret)

On your developer machine (with `cryptography` installed):

```bash
python desktop/keygen.py generate-keys
```

This creates `desktop/private_key.pem` (gitignored, **never distribute**) and updates `DEFAULT_PUBLIC_KEY_B64` in `desktop/licensing.py`.
For GitHub Actions builds, you can instead set a repository secret `HORILLA_LICENSE_PUBKEY` to the printed base64 public key.

## 2. Build the Windows 64-bit Installer

### Option A: GitHub Actions (Recommended from Linux/macOS)
Trigger the **Build Windows 64-bit Installer** workflow (`.github/workflows/build-windows.yml`) via **Actions → Run workflow** or by pushing a tag `v*-desktop`. Download `HorillaHR-Setup-x64.exe` from the workflow artifacts.

### Option B: Locally on Windows 10/11 (x64)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r desktop\requirements-desktop.txt
$env:SECRET_KEY = "build-time-collectstatic-placeholder"
python manage.py collectstatic --noinput
pyinstaller desktop\horilla.spec --distpath desktop\dist --workpath desktop\build
iscc desktop\installer.iss
```
Output: `desktop\Output\HorillaHR-Setup-x64.exe`.

## 3. Issuing a Client License Key (After 30-Day Trial)

Ask the client for the **Machine ID** shown on the activation screen, then run:

```bash
python desktop/keygen.py issue --machine-id <CLIENT_MACHINE_ID> --to "Client Name" --days 365
```

Use `--days 0` for a perpetual license or `--machine-id "*"` for an unbound key.
