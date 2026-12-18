"""Unit tests for Horilla HR 30-day trial and Ed25519 licensing."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from desktop import licensing


class LicensingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.app_dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_trial_starts_at_30_days_and_expires_after_30_days(self) -> None:
        t0 = 1_700_000_000.0
        s0 = licensing.check_license_status(app_dir=self.app_dir, now_utc=t0)
        self.assertTrue(s0.valid)
        self.assertEqual(s0.mode, "trial")
        self.assertEqual(s0.days_remaining, 30)

        s15 = licensing.check_license_status(
            app_dir=self.app_dir, now_utc=t0 + 15 * licensing.SECONDS_PER_DAY
        )
        self.assertTrue(s15.valid)
        self.assertEqual(s15.mode, "trial")
        self.assertEqual(s15.days_remaining, 15)

        s31 = licensing.check_license_status(
            app_dir=self.app_dir, now_utc=t0 + 31 * licensing.SECONDS_PER_DAY
        )
        self.assertFalse(s31.valid)
        self.assertEqual(s31.mode, "expired")
        self.assertEqual(s31.days_remaining, 0)

    def test_clock_rollback_detected(self) -> None:
        t0 = 1_700_000_000.0
        licensing.check_license_status(app_dir=self.app_dir, now_utc=t0)
        licensing.check_license_status(
            app_dir=self.app_dir, now_utc=t0 + 5 * licensing.SECONDS_PER_DAY
        )
        rolled_back = licensing.check_license_status(
            app_dir=self.app_dir, now_utc=t0 + 1 * licensing.SECONDS_PER_DAY
        )
        self.assertFalse(rolled_back.valid)
        self.assertEqual(rolled_back.mode, "tampered")

    def test_corrupted_trial_file_detected(self) -> None:
        (self.app_dir / ".trial.dat").write_text("not-a-valid-fernet-token", encoding="utf-8")
        status = licensing.check_license_status(app_dir=self.app_dir, now_utc=1_700_000_000.0)
        self.assertFalse(status.valid)
        self.assertEqual(status.mode, "tampered")

    def test_ed25519_issue_and_verify_license(self) -> None:
        priv_path = Path(__file__).resolve().parent.parent / "private_key.pem"
        if not priv_path.exists():
            self.skipTest("private_key.pem not generated")

        mid = licensing.get_machine_id()
        proc = subprocess.run(
            [
                sys.executable,
                "desktop/keygen.py",
                "issue",
                "--machine-id",
                mid,
                "--to",
                "Acme Corp",
                "--days",
                "365",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        token = proc.stdout.strip()
        activated = licensing.activate_license(token, app_dir=self.app_dir)
        self.assertTrue(activated.valid)
        self.assertEqual(activated.mode, "licensed")
        self.assertEqual(activated.licensed_to, "Acme Corp")

        # Subsequent check uses saved license even if trial expired
        status = licensing.check_license_status(app_dir=self.app_dir)
        self.assertTrue(status.valid)
        self.assertEqual(status.mode, "licensed")

        # Wrong machine ID is rejected
        wrong = licensing.verify_license_key(token, machine_id="DIFFERENTMACHINE12345678")
        self.assertFalse(wrong.valid)
        self.assertIn("another machine", wrong.reason)

        # Tampered payload is rejected
        payload_b64, sig_b64 = token.split(".", 1)
        tampered_payload = licensing._b64u_encode(
            json.dumps({"machine_id": "*", "licensed_to": "Hacker", "expires_at": None}).encode()
        )
        tampered = licensing.verify_license_key(f"{tampered_payload}.{sig_b64}", machine_id=mid)
        self.assertFalse(tampered.valid)


if __name__ == "__main__":
    unittest.main()
