"""Private CLI tool for generating Ed25519 keys and issuing Horilla HR desktop licenses.

NEVER bundle this file or private_key.pem into the client installer.
"""

from __future__ import annotations

import argparse
import base64
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

DEFAULT_PRIVKEY_PATH = Path(__file__).resolve().parent / "private_key.pem"
LICENSING_PY_PATH = Path(__file__).resolve().parent / "licensing.py"


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def cmd_generate_keys(priv_path: Path, update_source: bool) -> None:
    if priv_path.exists():
        raise SystemExit(f"Refusing to overwrite existing private key at {priv_path}")

    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    priv_path.write_bytes(priv_pem)
    priv_path.chmod(0o600)

    pub_raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    pub_b64 = base64.b64encode(pub_raw).decode("ascii")

    print(f"Private key saved to: {priv_path} (KEEP SECRET, NEVER DISTRIBUTE)")
    print(f"Public key (base64):  {pub_b64}")

    if update_source and LICENSING_PY_PATH.exists():
        text = LICENSING_PY_PATH.read_text(encoding="utf-8")
        placeholder = '"REPLACE_WITH_YOUR_ED25519_PUBLIC_KEY_B64"'
        if placeholder in text:
            LICENSING_PY_PATH.write_text(
                text.replace(placeholder, f'"{pub_b64}"', 1),
                encoding="utf-8",
            )
            print(f"Updated DEFAULT_PUBLIC_KEY_B64 in {LICENSING_PY_PATH}")


def cmd_issue(priv_path: Path, machine_id: str, licensed_to: str, days: int) -> None:
    if not priv_path.exists():
        raise SystemExit(f"Private key not found at {priv_path}. Run `generate-keys` first.")

    private_key = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
    if not isinstance(private_key, ed25519.Ed25519PrivateKey):
        raise SystemExit("Expected an Ed25519 private key.")

    expires_at = None
    if days > 0:
        exp = datetime.now(timezone.utc) + timedelta(days=days)
        expires_at = exp.strftime("%Y-%m-%d")

    payload = {
        "machine_id": machine_id.strip().upper(),
        "licensed_to": licensed_to.strip(),
        "expires_at": expires_at,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signature = private_key.sign(payload_bytes)

    token = f"{_b64u_encode(payload_bytes)}.{_b64u_encode(signature)}"
    print(token)


def main() -> None:
    parser = argparse.ArgumentParser(description="Horilla HR Desktop License Keygen")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate-keys", help="Generate a new Ed25519 signing keypair")
    gen.add_argument("--priv", type=Path, default=DEFAULT_PRIVKEY_PATH)
    gen.add_argument("--no-update", action="store_true", help="Do not patch desktop/licensing.py")

    issue = sub.add_parser("issue", help="Issue a signed license key for a client")
    issue.add_argument("--priv", type=Path, default=DEFAULT_PRIVKEY_PATH)
    issue.add_argument("--machine-id", required=True, help="Client Machine ID (or '*' for any)")
    issue.add_argument("--to", required=True, help="Client / company name")
    issue.add_argument("--days", type=int, default=365, help="Validity in days (0 = perpetual)")

    args = parser.parse_args()
    if args.command == "generate-keys":
        cmd_generate_keys(args.priv, update_source=not args.no_update)
    elif args.command == "issue":
        cmd_issue(args.priv, args.machine_id, args.to, args.days)


if __name__ == "__main__":
    main()
