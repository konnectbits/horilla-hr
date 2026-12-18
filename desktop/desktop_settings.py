"""Django settings overlay for offline Windows desktop execution."""

import os

from horilla.settings import *  # noqa: F401, F403

# Localhost HTTP inside the embedded WebView2 window cannot use Secure cookies.
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False

# Keep client data in %LOCALAPPDATA%\HorillaHR\media
if os.environ.get("HORILLA_DESKTOP_MEDIA_ROOT"):
    MEDIA_ROOT = os.environ["HORILLA_DESKTOP_MEDIA_ROOT"]

# Disable outbound telemetry & update checks in offline client trial builds
HORILLA_TELEMETRY = False
HORILLA_VERSION_CHECK = False
