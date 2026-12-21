"""Zentrale Konfiguration für VereinsRadar (per Umgebungsvariablen überschreibbar)."""
from __future__ import annotations

import os
from pathlib import Path

VERSION = "1.1.0"

# Layout: .../backend/vereinsradar/config.py -> APP_ROOT ist .../app (Repo) bzw. /opt/vereinsradar (CT)
BASE_DIR = Path(__file__).resolve().parent
APP_ROOT = BASE_DIR.parent.parent

DATA_DIR = Path(os.environ.get("VR_DATA_DIR", "/var/lib/vereinsradar"))
DB_PATH = Path(os.environ.get("VR_DB_PATH", str(DATA_DIR / "vereinsradar.db")))
FRONTEND_DIST = Path(os.environ.get("VR_FRONTEND_DIST", str(APP_ROOT / "frontend" / "dist")))


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


# Bewusste Limits: Das Registerportal erlaubt max. 60 Abrufe/Stunde und untersagt
# systematische Massenabfragen. Eine Live-Suche = 3 HTTP-Anfragen (Startseite,
# Navigation, Suche) -> Default 20 Suchen/h ≈ 60 Abrufe/h.
DEFAULT_QUOTA_PER_HOUR = max(1, min(60, _int_env("VR_QUOTA_PER_HOUR", 20)))
MAX_QUOTA_PER_HOUR = 60
DEFAULT_CACHE_TTL_HOURS = max(1, min(168, _int_env("VR_CACHE_TTL_HOURS", 24)))
DEFAULT_WATCH_INTERVAL_HOURS = max(1, min(168, _int_env("VR_WATCH_INTERVAL_HOURS", 24)))
# Registerdetails (SI-XML) ändern sich selten -> 7 Tage Cache
DEFAULT_DETAILS_TTL_HOURS = max(1, min(720, _int_env("VR_DETAILS_TTL_HOURS", 168)))
# Ein Detailabruf = Suche + Dokument-Download, wird mit 2 Quota-Einheiten gewertet
DETAIL_QUOTA_COST = 2

PORTAL_BASE = os.environ.get("VR_PORTAL_BASE", "https://www.handelsregister.de")
PORTAL_TIMEOUT = float(os.environ.get("VR_PORTAL_TIMEOUT", "30"))
PORTAL_USER_AGENT = os.environ.get(
    "VR_PORTAL_USER_AGENT",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/15.5 Safari/605.1.15",
)

# Zuständigkeitsfinder Baden-Württemberg (service-bw.de) + PLZ→AGS (OpenPLZ API)
ZUFI_BASE = os.environ.get("VR_ZUFI_BASE", "https://www.service-bw.de").rstrip("/")
ZUFI_LEISTUNG_ID = 78  # "Vereinsregister - Einsicht nehmen"
ZUFI_TIMEOUT = float(os.environ.get("VR_ZUFI_TIMEOUT", "20"))
OPENPLZ_BASE = os.environ.get("VR_OPENPLZ_BASE", "https://openplzapi.org/de").rstrip("/")
OPENPLZ_TIMEOUT = float(os.environ.get("VR_OPENPLZ_TIMEOUT", "15"))
ZUFI_CACHE_TTL_HOURS = max(1, min(720, _int_env("VR_ZUFI_CACHE_TTL_HOURS", 24)))

SESSION_DAYS = 7
COOKIE_NAME = "vr_session"
COOKIE_SECURE = os.environ.get("VR_COOKIE_SECURE", "0") == "1"
