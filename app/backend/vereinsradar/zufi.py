"""Zuständigkeitsfinder Baden-Württemberg (service-bw.de) + PLZ→AGS (OpenPLZ API).

Der Zuständigkeitsfinder des Landes Baden-Württemberg stellt seine Daten über eine
offene REST-API bereit (robots.txt erlaubt /rest/api/leistungen und /rest/api/suche):

  GET https://www.service-bw.de/rest/api/leistungen/78?plz=97941&ags=08128115
  GET https://www.service-bw.de/rest/api/suche?query=Vereinsregister

Leistung 78 ist „Vereinsregister - Einsicht nehmen“ und liefert die zuständige
Stelle (Amtsgericht) samt Kontaktdaten – aber keine Vereinsliste.

Die ZuFi-API braucht den Amtlichen Gemeindeschlüssel (AGS); eine reine PLZ
liefert keine Zuständigkeit. Deshalb wird die PLZ zuerst über die OpenPLZ-API
zu Gemeinde/AGS/Bundesland aufgelöst:
  GET https://openplzapi.org/de/Localities?postalCode=97941
Die gerichtliche Zuständigkeit wird nur für Baden-Württemberg abgedeckt.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any

import requests

from . import config, db

ZUFI_SERVICE_NAME = "Vereinsregister - Einsicht nehmen"


class ZufiError(Exception):
    """Fehler bei der Abfrage des Zuständigkeitsfinders oder der PLZ-Auflösung."""


def _http_get_json(url: str, params: dict[str, Any] | None, timeout: float) -> Any:
    try:
        response = requests.get(
            url,
            params=params or None,
            timeout=timeout,
            headers={
                "Accept": "application/json",
                "User-Agent": config.PORTAL_USER_AGENT,
            },
        )
    except requests.RequestException as exc:
        raise ZufiError(f"Netzwerkfehler bei {url}: {exc}") from exc
    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        raise ZufiError(f"{url} antwortete mit HTTP {response.status_code}.")
    try:
        return response.json()
    except ValueError as exc:
        raise ZufiError(f"Ungültige JSON-Antwort von {url}.") from exc


def _strip_html(value: str | None) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


# ── OpenPLZ: PLZ → Gemeinde, AGS, Bundesland ────────────────────────────────

def lookup_places(plz: str) -> list[dict[str, Any]]:
    """Löst eine PLZ über die OpenPLZ-API in Orte/Gemeinden mit AGS auf."""
    plz = (plz or "").strip()
    if not re.fullmatch(r"\d{5}", plz):
        raise ZufiError("Bitte eine gültige fünfstellige Postleitzahl angeben.")
    data = _http_get_json(f"{config.OPENPLZ_BASE}/Localities", {"postalCode": plz}, config.OPENPLZ_TIMEOUT)
    if data is None:
        return []
    if not isinstance(data, list):
        raise ZufiError("Unerwartete Antwort der PLZ-Auflösung.")
    places: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        municipality = item.get("municipality") or {}
        district = item.get("district") or {}
        state = item.get("federalState") or {}
        places.append(
            {
                "postal_code": str(item.get("postalCode") or plz),
                "name": item.get("name") or "",
                "municipality_key": str(municipality.get("key") or ""),
                "municipality_name": municipality.get("name") or "",
                "district_key": str(district.get("key") or ""),
                "district_name": district.get("name") or "",
                "state_key": str(state.get("key") or ""),
                "state_name": state.get("name") or "",
            }
        )
    return places


# ── service-bw ZuFi: zuständige Stelle + Leistungsbeschreibung ──────────────

def _parse_org_unit(raw: dict[str, Any]) -> dict[str, Any]:
    address = {}
    for entry in raw.get("anschriften") or []:
        if isinstance(entry, dict):
            address = entry
            break
    street = " ".join(
        part for part in [str(address.get("strasse") or "").strip(), str(address.get("hausnummer") or "").strip()] if part
    )
    channels: dict[str, str] = {}
    for item in raw.get("kommunikationsmoeglichkeiten") or []:
        if isinstance(item, dict) and item.get("kanal"):
            channels[str(item["kanal"]).upper()] = str(item.get("kennung") or "")
    role = raw.get("zustaendigkeitsrolle") or {}
    role_title = role.get("titel") if isinstance(role, dict) else ""
    return {
        "id": raw.get("id"),
        "name": raw.get("name") or "",
        "address": {
            "street": street,
            "zip": str(address.get("postleitzahl") or ""),
            "city": address.get("ort") or "",
        },
        "phone": channels.get("TELEFON", ""),
        "email": channels.get("EMAIL", ""),
        "fax": channels.get("FAX", ""),
        "egvp": channels.get("EGVP", ""),
        "role": role_title or "",
        "opening_hours": raw.get("oeffnungszeiten") or {},
        "contact_persons": raw.get("kontaktpersonen") or [],
    }


def _parse_formulare(raw: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "name": item.get("name") or "",
                "description": item.get("beschreibung") or "",
                "url": item.get("url") or "",
                "type": item.get("typ") or "",
            }
        )
    return out


def _parse_leistung(data: dict[str, Any]) -> dict[str, Any]:
    texts: dict[str, str] = {}
    for block in data.get("textbloecke") or []:
        if not isinstance(block, dict):
            continue
        typ = str(block.get("typ") or "")
        if typ and typ not in texts:
            texts[typ] = _strip_html(block.get("text"))
    return {
        "id": data.get("id"),
        "name": data.get("name") or ZUFI_SERVICE_NAME,
        "texts": texts,
        "formulare": _parse_formulare(data.get("formulare")),
        "organisationseinheiten": [
            _parse_org_unit(unit) for unit in data.get("organisationseinheiten") or [] if isinstance(unit, dict)
        ],
    }


def fetch_leistung(plz: str, ags: str) -> dict[str, Any]:
    """Holt Leistung 78 (Vereinsregister – Einsicht nehmen) für PLZ + AGS."""
    url = f"{config.ZUFI_BASE}/rest/api/leistungen/{config.ZUFI_LEISTUNG_ID}"
    data = _http_get_json(url, {"plz": plz, "ags": ags}, config.ZUFI_TIMEOUT)
    if not isinstance(data, dict):
        raise ZufiError("Der Zuständigkeitsfinder lieferte keine Daten zur Leistung.")
    return _parse_leistung(data)


def search_services(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Sucht Leistungen im Zuständigkeitsfinder (z. B. 'Vereinsregister')."""
    query = (query or "").strip()
    if len(query) < 2:
        raise ZufiError("Bitte einen Suchbegriff mit mindestens 2 Zeichen angeben.")
    url = f"{config.ZUFI_BASE}/rest/api/suche"
    data = _http_get_json(url, {"query": query}, config.ZUFI_TIMEOUT)
    if not isinstance(data, dict):
        return []
    items: list[dict[str, Any]] = []
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("typ") or "").upper() != "LEISTUNG":
            continue
        items.append(
            {
                "id": str(item.get("id") or ""),
                "name": item.get("name") or "",
                "summary": item.get("kurzbeschreibung") or "",
                "url": f"{config.ZUFI_BASE.rstrip('/')}/zufi/leistungen/{item.get('id')}",
            }
        )
        if len(items) >= max(1, min(20, int(limit))):
            break
    return items


# ── Cache (SQLite) ──────────────────────────────────────────────────────────

def _cache_get(key: str) -> Any | None:
    try:
        with db.db() as conn:
            row = conn.execute("SELECT fetched_at, payload_json FROM zufi_cache WHERE cache_key = ?", (key,)).fetchone()
    except Exception:
        return None
    if row is None:
        return None
    try:
        age = db.parse_iso(db.utcnow()) - db.parse_iso(row["fetched_at"])
    except ValueError:
        return None
    if age.total_seconds() > config.ZUFI_CACHE_TTL_HOURS * 3600:
        return None
    return db.load_json(row["payload_json"], None)


def _cache_set(key: str, payload: Any) -> None:
    try:
        with db.db() as conn:
            conn.execute(
                "INSERT INTO zufi_cache(cache_key, fetched_at, payload_json) VALUES (?, ?, ?) "
                "ON CONFLICT(cache_key) DO UPDATE SET fetched_at = excluded.fetched_at, payload_json = excluded.payload_json",
                (key, db.utcnow(), json.dumps(payload, ensure_ascii=False)),
            )
    except Exception:
        pass


# ── Öffentliche Komfort-Funktion ────────────────────────────────────────────

def find_court(plz: str, ags: str = "", *, use_cache: bool = True) -> dict[str, Any]:
    """Ermittelt für eine PLZ (und optional AGS) das zuständige Vereinsregister-Gericht.

    Liefert ein strukturiertes Ergebnis, auch wenn die PLZ außerhalb Baden-Württembergs
    liegt (dort ist der BW-Zuständigkeitsfinder nicht zuständig -> supported=False).
    """
    plz = (plz or "").strip()
    ags = (ags or "").strip()
    if not re.fullmatch(r"\d{5}", plz):
        raise ZufiError("Bitte eine gültige fünfstellige Postleitzahl angeben.")
    if ags and not re.fullmatch(r"\d{8,9}", ags):
        raise ZufiError("Ungültiger Amtlicher Gemeindeschlüssel (AGS).")

    cache_key = f"court:{plz}:{ags}"
    if use_cache:
        cached = _cache_get(cache_key)
        if cached is not None:
            cached["cached"] = True
            return cached

    places = lookup_places(plz)
    if not places:
        result = {
            "supported": False,
            "reason": "plz_unknown",
            "plz": plz,
            "places": [],
            "courts": [],
            "court": None,
            "service": None,
            "hint": f"Zur Postleitzahl {plz} wurde kein Ort gefunden.",
            "cached": False,
        }
        if use_cache:
            _cache_set(cache_key, result)
        return result

    states = sorted({p["state_name"] for p in places if p["state_name"]})
    bw_places = [p for p in places if p["state_name"] == "Baden-Württemberg"]
    base = {
        "plz": plz,
        "places": places,
        "federal_states": states,
        "ags": ags or (bw_places[0]["municipality_key"] if bw_places else places[0]["municipality_key"]),
        "court": None,
        "courts": [],
        "service": None,
        "cached": False,
    }

    if not bw_places:
        base.update(
            {
                "supported": False,
                "reason": "ausserhalb_bw",
                "hint": (
                    "Der Zuständigkeitsfinder Baden-Württemberg deckt nur Baden-Württemberg ab. "
                    f"Für {', '.join(states) or 'dieses Bundesland'} ist das zuständige Amtsgericht "
                    "über das Registerportal (handelsregister.de) zu ermitteln."
                ),
            }
        )
        if use_cache:
            _cache_set(cache_key, base)
        return base

    if ags:
        # Explizit übergebener AGS: nur nutzen, wenn er zu einem BW-Ort passt (sonst trotzdem versuchen).
        bw_places = [p for p in bw_places if p["municipality_key"] == ags] or bw_places

    last_error: Exception | None = None
    for place in bw_places:
        try:
            service = fetch_leistung(plz, place["municipality_key"])
            last_error = None
            break
        except ZufiError as exc:
            last_error = exc
            service = None
    if last_error is not None:
        raise last_error
    assert service is not None

    courts = service.get("organisationseinheiten") or []
    base.update(
        {
            "supported": True,
            "reason": "",
            "ags": (bw_places[0]["municipality_key"] if bw_places else base["ags"]),
            "courts": courts,
            "court": courts[0] if courts else None,
            "service": {
                "name": service.get("name") or ZUFI_SERVICE_NAME,
                "texts": service.get("texts") or {},
                "formulare": service.get("formulare") or [],
            },
            "hint": "",
        }
    )
    if use_cache:
        _cache_set(cache_key, base)
    return base
