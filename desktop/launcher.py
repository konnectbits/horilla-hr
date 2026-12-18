"""Windows 64-bit desktop launcher for Horilla HR with 30-day trial enforcement."""

from __future__ import annotations

import html
import logging
import os
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Ensure project root (or PyInstaller bundle root) is on sys.path
if getattr(sys, "frozen", False):
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
else:
    BUNDLE_DIR = Path(__file__).resolve().parent.parent

if str(BUNDLE_DIR) not in sys.path:
    sys.path.insert(0, str(BUNDLE_DIR))

from desktop.licensing import (  # noqa: E402
    LicenseStatus,
    activate_license,
    check_license_status,
    get_app_data_dir,
)


def _setup_logging(app_dir: Path) -> logging.Logger:
    log_dir = app_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "horilla-desktop.log"

    # In PyInstaller console=False builds on Windows, sys.stdout/stderr are None.
    # Redirect them so libraries calling sys.stdout.write() or isatty() do not crash.
    if sys.stdout is None or sys.stderr is None:
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream

    logger = logging.getLogger("horilla.desktop")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    return logger


def _get_or_create_secret(path: Path, length: int = 64) -> str:
    if path.exists():
        val = path.read_text(encoding="utf-8").strip()
        if len(val) >= 32:
            return val
    val = secrets.token_urlsafe(length)
    path.write_text(val, encoding="utf-8")
    return val


DEFAULT_LAN_PORT = 8765


def _load_desktop_config(app_dir: Path) -> dict:
    """Load or initialize %LOCALAPPDATA%\\HorillaHR\\config.json."""
    import json

    cfg_path = app_dir / "config.json"
    defaults = {"lan_access": True, "port": DEFAULT_LAN_PORT}
    if cfg_path.exists():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {**defaults, **data}
        except Exception:
            pass
    cfg_path.write_text(json.dumps(defaults, indent=2), encoding="utf-8")
    return defaults


def _get_lan_ips() -> list[str]:
    """Best-effort discovery of local IPv4 addresses for ALLOWED_HOSTS / CSRF."""
    ips: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


def _find_free_port(preferred: int = 0) -> int:
    if preferred:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("0.0.0.0", preferred))
                return preferred
            except OSError:
                pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _configure_django_env(app_dir: Path, port: int, lan_access: bool, lan_ips: list[str]) -> None:
    db_path = app_dir / "horilla.sqlite3"
    media_dir = app_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    secret_key = _get_or_create_secret(app_dir / ".secret_key")
    db_init_pw = _get_or_create_secret(app_dir / ".db_init_pw", length=32)

    hosts = ["127.0.0.1", "localhost"]
    csrf_origins = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
    if lan_access:
        for ip in lan_ips:
            hosts.append(ip)
            csrf_origins.append(f"http://{ip}:{port}")
        hostname = socket.gethostname()
        if hostname:
            hosts.append(hostname)
            csrf_origins.append(f"http://{hostname}:{port}")

    os.environ["DJANGO_SETTINGS_MODULE"] = "desktop.desktop_settings"
    os.environ["DEBUG"] = "False"
    os.environ["SECRET_KEY"] = secret_key
    os.environ["DB_INIT_PASSWORD"] = db_init_pw
    os.environ["ALLOWED_HOSTS"] = ",".join(dict.fromkeys(hosts))
    os.environ["CSRF_TRUSTED_ORIGINS"] = ",".join(dict.fromkeys(csrf_origins))
    os.environ["DB_ENGINE"] = "django.db.backends.sqlite3"
    os.environ["DB_NAME"] = str(db_path)
    os.environ["HORILLA_DESKTOP_MEDIA_ROOT"] = str(media_dir)
    os.environ["HORILLA_TELEMETRY"] = "False"
    os.environ["HORILLA_VERSION_CHECK"] = "False"


def _activation_html(status: LicenseStatus) -> str:
    reason_safe = html.escape(status.reason)
    mid_safe = html.escape(status.machine_id)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>KonnectbitHRM — Activation Required</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: #0f172a; color: #e2e8f0; display: flex; align-items: center;
         justify-content: center; min-height: 100vh; margin: 0; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px;
           padding: 32px; max-width: 520px; width: 90%; box-shadow: 0 20px 50px rgba(0,0,0,0.4); }}
  h1 {{ margin: 0 0 8px; font-size: 22px; color: #f8fafc; }}
  p {{ margin: 0 0 16px; color: #94a3b8; line-height: 1.5; font-size: 14px; }}
  .box {{ background: #0f172a; border: 1px solid #334155; border-radius: 8px;
          padding: 12px; font-family: Consolas, monospace; font-size: 13px;
          color: #38bdf8; margin-bottom: 16px; word-break: break-all; }}
  textarea {{ width: 100%; box-sizing: border-box; height: 96px; background: #0f172a;
              color: #f8fafc; border: 1px solid #475569; border-radius: 8px;
              padding: 10px; font-family: Consolas, monospace; font-size: 12px; resize: vertical; }}
  button {{ margin-top: 14px; background: #2563eb; color: #fff; border: none;
            border-radius: 8px; padding: 10px 18px; font-size: 14px; font-weight: 600;
            cursor: pointer; width: 100%; }}
  button:hover {{ background: #1d4ed8; }}
  .err {{ color: #f87171; font-size: 13px; margin-top: 10px; min-height: 18px; }}
</style>
</head>
<body>
  <div class="card">
    <h1>KonnectbitHRM — License Activation</h1>
    <p>{reason_safe}</p>
    <p>Send your Machine ID below to your vendor to receive a license key:</p>
    <div class="box">{mid_safe}</div>
    <textarea id="key" placeholder="Paste your signed license key here..."></textarea>
    <button onclick="submitKey()">Activate License</button>
    <div id="msg" class="err"></div>
  </div>
  <script>
    async function submitKey() {{
      const key = document.getElementById('key').value.trim();
      const msg = document.getElementById('msg');
      msg.textContent = '';
      if (!key) {{ msg.textContent = 'Please paste a license key.'; return; }}
      const res = await window.pywebview.api.activate(key);
      if (res && res.valid) {{
        window.location.href = res.url;
      }} else {{
        msg.textContent = (res && res.reason) ? res.reason : 'Activation failed.';
      }}
    }}
  </script>
</body>
</html>"""


def _loading_html(status: LicenseStatus) -> str:
    badge = (
        f"30-Day Evaluation Trial — {status.days_remaining} day(s) remaining"
        if status.mode == "trial"
        else f"Licensed to {html.escape(status.licensed_to or 'Client')}"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: #0f172a; color: #e2e8f0; display: flex; flex-direction: column;
         align-items: center; justify-content: center; height: 100vh; margin: 0; }}
  .spinner {{ width: 40px; height: 40px; border: 4px solid #334155;
              border-top-color: #38bdf8; border-radius: 50%; animation: spin 0.9s linear infinite; }}
  @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
  h2 {{ margin: 18px 0 6px; font-size: 20px; }}
  p {{ margin: 0; color: #94a3b8; font-size: 13px; }}
</style>
</head>
<body>
  <div class="spinner"></div>
  <h2>Starting KonnectbitHRM...</h2>
  <p>{badge}</p>
</body>
</html>"""


def _error_html(error_text: str, log_path: Path) -> str:
    err_safe = html.escape(error_text)
    log_safe = html.escape(str(log_path))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: #0f172a; color: #e2e8f0; padding: 32px; margin: 0; }}
  .card {{ background: #1e293b; border: 1px solid #ef4444; border-radius: 12px;
           padding: 24px; max-width: 820px; margin: 24px auto; }}
  h2 {{ margin: 0 0 8px; color: #f87171; font-size: 20px; }}
  p {{ color: #cbd5e1; font-size: 13px; }}
  pre {{ background: #0f172a; border: 1px solid #334155; border-radius: 8px;
         padding: 14px; overflow-x: auto; font-size: 12px; color: #fca5a5; white-space: pre-wrap; }}
</style>
</head>
<body>
  <div class="card">
    <h2>KonnectbitHRM failed to start</h2>
    <p>Log file: <code>{log_safe}</code></p>
    <pre>{err_safe}</pre>
  </div>
</body>
</html>"""


def main() -> None:
    import webview

    app_dir = get_app_data_dir()
    logger = _setup_logging(app_dir)
    logger.info("Starting Horilla HR Desktop (frozen=%s)", getattr(sys, "frozen", False))

    status = check_license_status(app_dir=app_dir)
    cfg = _load_desktop_config(app_dir)
    lan_access = bool(cfg.get("lan_access", True))
    preferred_port = int(cfg.get("port", DEFAULT_LAN_PORT)) if lan_access else 0
    port = _find_free_port(preferred_port)
    bind_host = "0.0.0.0" if lan_access else "127.0.0.1"
    lan_ips = _get_lan_ips() if lan_access else []
    base_url = f"http://127.0.0.1:{port}"
    server_started = threading.Event()
    startup_error: list[str] = []

    def start_django_server() -> None:
        try:
            _configure_django_env(app_dir, port, lan_access, lan_ips)
            import django
            from django.core.management import call_command
            from django.core.wsgi import get_wsgi_application
            from waitress import serve

            django.setup()
            logger.info("Running database migrations...")
            call_command("migrate", "--noinput", verbosity=0)

            application = get_wsgi_application()
            server_started.set()
            logger.info("Serving Horilla HR on %s:%s (lan_ips=%s)", bind_host, port, lan_ips)
            serve(application, host=bind_host, port=port, threads=8, _quiet=True)
        except Exception:
            err = traceback.format_exc()
            startup_error.append(err)
            logger.exception("Fatal error starting Horilla HR backend")

    class DesktopApi:
        def activate(self, key_str: str) -> dict:
            res = activate_license(key_str, app_dir=app_dir)
            if res.valid:
                threading.Thread(target=start_django_server, daemon=True).start()
                if _wait_for_server(base_url, timeout=60):
                    return {"valid": True, "url": base_url}
                reason = startup_error[0] if startup_error else "Activated, but backend failed to start. Check logs."
                return {"valid": False, "reason": reason}
            return {"valid": False, "reason": res.reason}

    def _wait_for_server(url: str, timeout: float = 120.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if startup_error:
                return False
            try:
                with urllib.request.urlopen(url, timeout=2):
                    return True
            except urllib.error.HTTPError as exc:
                if exc.code < 500:
                    return True
                time.sleep(0.35)
            except Exception:
                time.sleep(0.35)
        return False

    if status.valid:
        lan_suffix = f" | LAN: http://{lan_ips[0]}:{port}" if (lan_access and lan_ips) else ""
        title = (
            f"KonnectbitHRM — Trial ({status.days_remaining} day(s) left){lan_suffix}"
            if status.mode == "trial"
            else f"KonnectbitHRM — {status.licensed_to or 'Licensed'}{lan_suffix}"
        )
        threading.Thread(target=start_django_server, daemon=True).start()
        window = webview.create_window(
            title,
            html=_loading_html(status),
            width=1280,
            height=840,
            min_size=(1024, 680),
        )

        def on_loaded() -> None:
            if _wait_for_server(base_url, timeout=120):
                window.load_url(base_url)
            else:
                msg = startup_error[0] if startup_error else "Timed out waiting for Horilla HR server to respond."
                window.load_html(_error_html(msg, app_dir / "logs" / "horilla-desktop.log"))

        webview.start(on_loaded)
    else:
        window = webview.create_window(
            "KonnectbitHRM — Activation Required",
            html=_activation_html(status),
            js_api=DesktopApi(),
            width=640,
            height=520,
            resizable=False,
        )
        webview.start()


if __name__ == "__main__":
    main()
