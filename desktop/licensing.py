"""30-day trial enforcement and Ed25519 offline license verification."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidSignature
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization

TRIAL_DAYS = 30
SECONDS_PER_DAY = 86400
CLOCK_ROLLBACK_TOLERANCE_SECONDS = 3600  # 1 hour tolerance for DST/NTP adjustments
REGISTRY_SUBKEY = r"Software\KonnectbitHRM"
REGISTRY_VALUE = "TrialState"

# Replace this placeholder with your generated Ed25519 public key (raw 32 bytes, base64-encoded)
# via `python desktop/keygen.py generate-keys` or the HORILLA_LICENSE_PUBKEY build env var.
DEFAULT_PUBLIC_KEY_B64 = os.environ.get(
    "HORILLA_LICENSE_PUBKEY",
    "UyNDQ0IVMp9HZ10a//oZKvoZbxU/bcCfkjrg9NFrMgA=",
)


@dataclass(frozen=True)
class LicenseStatus:
    """Result of evaluating the current trial or license state."""

    valid: bool
    mode: str  # "licensed", "trial", "expired", "tampered"
    days_remaining: int
    reason: str
    machine_id: str
    licensed_to: Optional[str] = None
    expires_at: Optional[str] = None


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def get_app_data_dir() -> Path:
    """Return the per-user writable application data directory."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    app_dir = base / "KonnectbitHRM"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def get_machine_id() -> str:
    """Compute a stable, privacy-preserving hardware fingerprint for this machine."""
    parts = [platform.machine(), platform.system()]
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
                0,
                winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
            ) as key:
                guid, _ = winreg.QueryValueEx(key, "MachineGuid")
                parts.append(str(guid))
        except OSError:
            parts.append(str(uuid.getnode()))
    else:
        parts.append(str(uuid.getnode()))

    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return digest[:24].upper()


def _derive_fernet(machine_id: str) -> Fernet:
    raw = hashlib.sha256(f"KonnectbitHRM-Trial-v1::{machine_id}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(raw))


def _read_registry_state() -> Optional[str]:
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_SUBKEY) as key:
            value, _ = winreg.QueryValueEx(key, REGISTRY_VALUE)
            return str(value)
    except OSError:
        return None


def _write_registry_state(token: str) -> None:
    if os.name != "nt":
        return
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REGISTRY_SUBKEY) as key:
            winreg.SetValueEx(key, REGISTRY_VALUE, 0, winreg.REG_SZ, token)
    except OSError:
        pass


def _load_public_key(pubkey_b64: str = DEFAULT_PUBLIC_KEY_B64) -> Optional[ed25519.Ed25519PublicKey]:
    if not pubkey_b64 or pubkey_b64.startswith("REPLACE_WITH"):
        return None
    try:
        raw = base64.b64decode(pubkey_b64)
        if len(raw) == 32:
            return ed25519.Ed25519PublicKey.from_public_bytes(raw)
        loaded = serialization.load_pem_public_key(raw)
        if isinstance(loaded, ed25519.Ed25519PublicKey):
            return loaded
    except Exception:
        return None
    return None


def verify_license_key(
    key_str: str,
    machine_id: Optional[str] = None,
    pubkey_b64: str = DEFAULT_PUBLIC_KEY_B64,
    now_utc: Optional[float] = None,
) -> LicenseStatus:
    """Validate an Ed25519-signed license key for the current machine."""
    mid = machine_id or get_machine_id()
    now = now_utc if now_utc is not None else time.time()

    pub = _load_public_key(pubkey_b64)
    if pub is None:
        return LicenseStatus(
            valid=False,
            mode="expired",
            days_remaining=0,
            reason="License verification key is not configured in this build.",
            machine_id=mid,
        )

    try:
        payload_b64, sig_b64 = key_str.strip().split(".", 1)
        payload_bytes = _b64u_decode(payload_b64)
        sig_bytes = _b64u_decode(sig_b64)
        pub.verify(sig_bytes, payload_bytes)
        payload = json.loads(payload_bytes.decode("utf-8"))
    except (ValueError, InvalidSignature, UnicodeDecodeError, json.JSONDecodeError):
        return LicenseStatus(
            valid=False,
            mode="expired",
            days_remaining=0,
            reason="Invalid or corrupted license key.",
            machine_id=mid,
        )

    target_mid = str(payload.get("machine_id", "")).upper()
    if target_mid not in (mid, "*"):
        return LicenseStatus(
            valid=False,
            mode="expired",
            days_remaining=0,
            reason=f"License key is bound to another machine ({target_mid}).",
            machine_id=mid,
        )

    expires_at = payload.get("expires_at")
    days_remaining = 36500
    if expires_at:
        try:
            exp_dt = datetime.strptime(expires_at, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            # Valid through the end of the expiration day UTC
            exp_ts = exp_dt.timestamp() + SECONDS_PER_DAY
            if now > exp_ts:
                return LicenseStatus(
                    valid=False,
                    mode="expired",
                    days_remaining=0,
                    reason=f"License expired on {expires_at}.",
                    machine_id=mid,
                    licensed_to=payload.get("licensed_to"),
                    expires_at=expires_at,
                )
            days_remaining = max(0, int((exp_ts - now) // SECONDS_PER_DAY))
        except ValueError:
            return LicenseStatus(
                valid=False,
                mode="expired",
                days_remaining=0,
                reason="License expiration date is malformed.",
                machine_id=mid,
            )

    return LicenseStatus(
        valid=True,
        mode="licensed",
        days_remaining=days_remaining,
        reason="Licensed",
        machine_id=mid,
        licensed_to=payload.get("licensed_to", "Licensed Client"),
        expires_at=expires_at,
    )


def activate_license(key_str: str, app_dir: Optional[Path] = None) -> LicenseStatus:
    """Verify and persist a license key if valid."""
    status = verify_license_key(key_str)
    if status.valid:
        target_dir = app_dir or get_app_data_dir()
        (target_dir / "license.key").write_text(key_str.strip(), encoding="utf-8")
    return status


def check_license_status(
    app_dir: Optional[Path] = None,
    now_utc: Optional[float] = None,
) -> LicenseStatus:
    """Evaluate activated license first, otherwise enforce the 30-day trial."""
    target_dir = app_dir or get_app_data_dir()
    mid = get_machine_id()
    now = now_utc if now_utc is not None else time.time()

    license_file = target_dir / "license.key"
    if license_file.exists():
        saved_key = license_file.read_text(encoding="utf-8").strip()
        if saved_key:
            lic_status = verify_license_key(saved_key, machine_id=mid, now_utc=now)
            if lic_status.valid:
                return lic_status

    trial_file = target_dir / ".trial.dat"
    fernet = _derive_fernet(mid)

    candidates = []
    if trial_file.exists():
        candidates.append(trial_file.read_text(encoding="utf-8").strip())
    reg_token = _read_registry_state()
    if reg_token:
        candidates.append(reg_token.strip())

    parsed_states = []
    for token in candidates:
        try:
            raw = fernet.decrypt(token.encode("ascii"))
            data = json.loads(raw.decode("utf-8"))
            if data.get("machine_id") == mid:
                parsed_states.append(data)
        except (InvalidToken, json.JSONDecodeError, ValueError):
            # Tampered state detected
            return LicenseStatus(
                valid=False,
                mode="tampered",
                days_remaining=0,
                reason="Trial state integrity check failed. Please enter a license key.",
                machine_id=mid,
            )

    if not parsed_states:
        state = {
            "machine_id": mid,
            "first_run_utc": now,
            "last_seen_utc": now,
        }
    else:
        # Take the earliest first_run and latest last_seen across file & registry mirrors
        first_run = min(float(s["first_run_utc"]) for s in parsed_states)
        last_seen = max(float(s["last_seen_utc"]) for s in parsed_states)

        if now < last_seen - CLOCK_ROLLBACK_TOLERANCE_SECONDS:
            return LicenseStatus(
                valid=False,
                mode="tampered",
                days_remaining=0,
                reason="System clock rollback detected. Please restore the system clock or enter a license key.",
                machine_id=mid,
            )

        state = {
            "machine_id": mid,
            "first_run_utc": first_run,
            "last_seen_utc": max(last_seen, now),
        }

    encrypted = fernet.encrypt(json.dumps(state).encode("utf-8")).decode("ascii")
    trial_file.write_text(encrypted, encoding="utf-8")
    _write_registry_state(encrypted)

    elapsed_days = (now - state["first_run_utc"]) / SECONDS_PER_DAY
    remaining = max(0, int(TRIAL_DAYS - elapsed_days + 0.9999))
    if elapsed_days > TRIAL_DAYS:
        return LicenseStatus(
            valid=False,
            mode="expired",
            days_remaining=0,
            reason=f"Your {TRIAL_DAYS}-day evaluation trial has ended.",
            machine_id=mid,
        )

    return LicenseStatus(
        valid=True,
        mode="trial",
        days_remaining=remaining,
        reason=f"30-day evaluation trial ({remaining} day(s) remaining).",
        machine_id=mid,
    )
