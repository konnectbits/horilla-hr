# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Horilla HR Windows 64-bit Desktop."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

datas = []
binaries = []
hiddenimports = []

# Collect full packages (data files, templates, submodules, binaries) for third-party deps
COLLECT_PKGS = (
    "en_core_web_sm",
    "spacy",
    "thinc",
    "preshed",
    "whitenoise",
    "webview",
    "waitress",
    "django",
    "notifications",
    "mathfilters",
    "corsheaders",
    "simple_history",
    "django_filters",
    "widget_tweaks",
    "auditlog",
    "django_apscheduler",
    "apscheduler",
    "axes",
    "rest_framework",
    "rest_framework_simplejwt",
    "drf_yasg",
    "import_export",
    "storages",
    "xhtml2pdf",
    "reportlab",
    "svglib",
    "bleach",
    "tinycss2",
    "bs4",
    "openpyxl",
    "xlsxwriter",
    "fitz",
    "pymupdf",
    "zk",
    "pyzk",
    "pandas",
    "numpy",
    "dateutil",
    "pytz",
    "jwt",
    "model_utils",
    "swapper",
    "pdfkit",
    "requests_oauthlib",
    "googleapiclient",
    "google_auth_oauthlib",
    "click",
    "geopy",
    "phonenumbers",
    "pycountry",
    "arabic_reshaper",
    "bidi",
    "rapidfuzz",
    "PIL",
    "environ",
    "cryptography",
    "requests",
    "sentry_sdk",
)

for pkg in COLLECT_PKGS:
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

# Bundle Django project apps, templates, staticfiles, and locales
APP_DIRS = [
    "accessibility", "additional_info", "asset", "attendance", "auth", "base",
    "biometric", "dynamic_fields", "employee", "facedetection", "geofencing",
    "helpdesk", "horilla", "horilla_api", "horilla_audit", "horilla_auth",
    "horilla_automations", "horilla_backup", "horilla_crumbs", "horilla_dbtemplate",
    "horilla_documents", "horilla_firma", "horilla_ldap", "horilla_meet",
    "horilla_sso", "horilla_theme", "horilla_tour", "horilla_views",
    "horilla_widgets", "leave", "load_data", "master_import", "notifications",
    "offboarding", "onboarding", "outlook_auth", "payroll", "pms", "project",
    "recruitment", "report", "static", "staticfiles", "surveys", "templates",
    "whatsapp",
]

for folder in APP_DIRS:
    src = ROOT / folder
    if src.exists():
        datas.append((str(src), folder))
        if (src / "__init__.py").exists():
            hiddenimports += collect_submodules(folder)

hiddenimports += [
    "venv",
    "desktop.desktop_settings",
    "desktop.licensing",
    "horilla.urls",
    "horilla.wsgi",
    "horilla.settings",
    "horilla.settings.base",
    "horilla.settings.addons",
    "horilla.settings.security",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
]

a = Analysis(
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["desktop.keygen"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="KonnectbitHRM",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="KonnectbitHRM",
)
