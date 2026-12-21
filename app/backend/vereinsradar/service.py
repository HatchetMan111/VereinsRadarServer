"""Fachlogik: Suche, Cache, Quota, Änderungserkennung, Watchlist, Statistiken, Export."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import config, db, demo, details, portal
from .db import get_int_setting, get_setting, load_json, parse_iso, set_setting, utcnow

PORTAL_SEARCH_URL = portal.PORTAL_SEARCH_URL
VEREIN_FIELDS = (
    "name",
    "seat",
    "state",
    "court",
    "register_number",
    "register_type",
    "status",
    "documents",
    "history",
)
CHANGE_FIELD_LABELS = {
    "name": "Vereinsname",
    "seat": "Sitz",
    "state": "Bundesland",
    "court": "Registergericht",
    "register_number": "Registernummer",
    "register_type": "Registerart",
    "status": "Status",
    "documents": "Dokumente",
    "history": "Historie",
}


class QuotaExceeded(Exception):
    def __init__(self, quota: dict[str, Any]):
        self.quota = quota
        super().__init__("Stunden-Quota für Portal-Abrufe ausgeschöpft.")


class SearchValidationError(ValueError):
    pass


# ── Quota ───────────────────────────────────────────────────────────────────

def _quota_status(conn: Any, now: datetime | None = None) -> dict[str, Any]:
    limit = max(1, min(config.MAX_QUOTA_PER_HOUR, get_int_setting(conn, "quota_per_hour", config.DEFAULT_QUOTA_PER_HOUR)))
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        """SELECT ts, kind FROM api_requests
           WHERE kind IN ('portal_search', 'portal_detail') AND ts >= ? ORDER BY ts ASC""",
        (cutoff,),
    ).fetchall()
    used = sum(config.DETAIL_QUOTA_COST if row["kind"] == "portal_detail" else 1 for row in rows)
    reset_at = None
    if rows:
        reset_at = (parse_iso(rows[0]["ts"]) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "limit": limit,
        "used": used,
        "remaining": max(0, limit - used),
        "reset_at": reset_at,
        "window_minutes": 60,
    }


def quota_status() -> dict[str, Any]:
    with db.db() as conn:
        return _quota_status(conn)


# ── Parameter ───────────────────────────────────────────────────────────────

def normalize_params(payload: dict[str, Any]) -> dict[str, Any]:
    q = re.sub(r"\s+", " ", (payload.get("q") or "").strip())
    if len(q) > 200:
        raise SearchValidationError("Der Suchbegriff darf höchstens 200 Zeichen lang sein.")

    mode = (payload.get("mode") or "all").strip().lower()
    if mode not in portal.MODES:
        raise SearchValidationError("Ungültiger Suchmodus (erlaubt: all, min, exact).")

    state = (payload.get("state") or "").strip()
    if state and state not in portal.STATES:
        raise SearchValidationError("Ungültiges Bundesland.")

    court = (payload.get("court") or "").strip()
    if court and court not in portal.COURT_CODES:
        raise SearchValidationError("Ungültiges Registergericht.")

    city = re.sub(r"\s+", " ", (payload.get("city") or "").strip())[:100]

    register_number = (payload.get("register_number") or "").strip()[:40].upper()
    if register_number and re.fullmatch(r"\d+[A-Z]?", register_number):
        register_number = f"VR {register_number}"

    if not (q or city or court or register_number):
        raise SearchValidationError(
            "Bitte einen Suchbegriff, einen Ort oder ein Registergericht angeben."
        )

    try:
        page_size = int(payload.get("page_size") or 100)
    except (TypeError, ValueError):
        page_size = 100
    if page_size not in portal.PAGE_SIZES:
        page_size = 100

    return {
        "q": q,
        "mode": mode,
        "similar": bool(payload.get("similar")),
        "include_deleted": bool(payload.get("include_deleted")),
        "register_type": "VR",
        "state": state,
        "court": court,
        "register_number": register_number,
        "city": city,
        "page_size": page_size,
    }


def cache_key(params: dict[str, Any]) -> str:
    canonical = json.dumps(params, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ── Vereins-Helfer ──────────────────────────────────────────────────────────

def identity_key(court: str, register_number: str) -> str:
    return f"{(court or '').strip().casefold()}|{(register_number or '').strip().casefold()}"


def _fields_from_result(result: dict[str, Any]) -> dict[str, Any]:
    name = (result.get("name") or "").strip()
    register_type = (result.get("register_type") or "VR").strip().upper()
    return {
        "name": name,
        "seat": (result.get("seat") or "").strip(),
        "state": (result.get("state") or "").strip(),
        "court": (result.get("court") or "").strip(),
        "register_number": (result.get("register_number") or "").strip(),
        "register_type": register_type,
        "status": (result.get("status") or "").strip(),
        "documents": list(result.get("documents") or []),
        "history": list(result.get("history") or []),
    }


def _fields_of_row(row: Any) -> dict[str, Any]:
    return {
        "name": row["name"],
        "seat": row["seat"],
        "state": row["state"],
        "court": row["court"],
        "register_number": row["register_number"],
        "register_type": row["register_type"],
        "status": row["status"],
        "documents": load_json(row["documents_json"], []),
        "history": load_json(row["history_json"], []),
    }


def _fields_hash(fields: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _value_to_text(value: Any) -> str:
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def _diff_fields(old: dict[str, Any], new: dict[str, Any]) -> list[tuple[str, str, str]]:
    changed: list[tuple[str, str, str]] = []
    for field in VEREIN_FIELDS:
        if old.get(field) != new.get(field):
            changed.append((field, _value_to_text(old.get(field)), _value_to_text(new.get(field))))
    return changed


def _verein_to_dict(row: Any, watched: bool | None = None) -> dict[str, Any]:
    data = {
        "id": row["id"],
        "identity_key": row["identity_key"],
        "name": row["name"],
        "seat": row["seat"],
        "state": row["state"],
        "court": row["court"],
        "register_number": row["register_number"],
        "register_type": row["register_type"],
        "status": row["status"],
        "documents": load_json(row["documents_json"], []),
        "history": load_json(row["history_json"], []),
        "source_url": row["source_url"],
        "is_demo": bool(row["is_demo"]),
        "first_seen": row["first_seen"],
        "last_seen": row["last_seen"],
        "last_changed": row["last_changed"],
    }
    if watched is not None:
        data["watched"] = watched
    return data


def _watch_ids(conn: Any) -> set[int]:
    return {row["verein_id"] for row in conn.execute("SELECT verein_id FROM watchlist").fetchall()}


def _upsert_verein(
    conn: Any, result: dict[str, Any], ts: str, *, is_demo: bool = False, source_url: str = PORTAL_SEARCH_URL
) -> tuple[int, bool, list[dict[str, Any]]]:
    fields = _fields_from_result(result)
    if not fields["name"] or not fields["court"] or not fields["register_number"]:
        raise portal.PortalFormatError("Treffer ohne Name/Gericht/Registernummer kann nicht gespeichert werden.")
    key = identity_key(fields["court"], fields["register_number"])
    existing = conn.execute("SELECT * FROM vereine WHERE identity_key = ?", (key,)).fetchone()
    fields_json = json.dumps(fields, ensure_ascii=False, sort_keys=True)
    digest = _fields_hash(fields)

    if existing is None:
        cur = conn.execute(
            """INSERT INTO vereine(identity_key, name, seat, state, court, register_number, register_type,
               status, documents_json, history_json, source_url, is_demo, first_seen, last_seen, last_changed)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)""",
            (
                key,
                fields["name"],
                fields["seat"],
                fields["state"],
                fields["court"],
                fields["register_number"],
                fields["register_type"],
                fields["status"],
                json.dumps(fields["documents"], ensure_ascii=False),
                json.dumps(fields["history"], ensure_ascii=False),
                source_url,
                1 if is_demo else 0,
                ts,
                ts,
            ),
        )
        verein_id = cur.lastrowid
        conn.execute(
            "INSERT INTO verein_snapshots(verein_id, fetched_at, fields_hash, fields_json) VALUES (?, ?, ?, ?)",
            (verein_id, ts, digest, fields_json),
        )
        return verein_id, True, []

    old_fields = _fields_of_row(existing)
    changed = _fields_hash(old_fields) != digest
    new_is_demo = 1 if (existing["is_demo"] and is_demo) else 0
    conn.execute(
        """UPDATE vereine SET name = ?, seat = ?, state = ?, court = ?, register_number = ?, register_type = ?,
           status = ?, documents_json = ?, history_json = ?, source_url = ?, is_demo = ?,
           last_seen = ?, last_changed = CASE WHEN ? = 1 THEN ? ELSE last_changed END
           WHERE id = ?""",
        (
            fields["name"],
            fields["seat"],
            fields["state"],
            fields["court"],
            fields["register_number"],
            fields["register_type"],
            fields["status"],
            json.dumps(fields["documents"], ensure_ascii=False),
            json.dumps(fields["history"], ensure_ascii=False),
            source_url or existing["source_url"],
            new_is_demo,
            ts,
            1 if changed else 0,
            ts,
            existing["id"],
        ),
    )
    changes: list[dict[str, Any]] = []
    if changed:
        conn.execute(
            "INSERT INTO verein_snapshots(verein_id, fetched_at, fields_hash, fields_json) VALUES (?, ?, ?, ?)",
            (existing["id"], ts, digest, fields_json),
        )
        in_watch = conn.execute(
            "SELECT 1 FROM watchlist WHERE verein_id = ? AND active = 1", (existing["id"],)
        ).fetchone()
        if in_watch:
            for field, old_value, new_value in _diff_fields(old_fields, fields):
                cur = conn.execute(
                    """INSERT INTO changes(verein_id, detected_at, change_type, field, old_value, new_value, acknowledged)
                       VALUES (?, ?, ?, ?, ?, ?, 0)""",
                    (existing["id"], ts, field, field, old_value, new_value),
                )
                changes.append(
                    {
                        "id": cur.lastrowid,
                        "verein_id": existing["id"],
                        "detected_at": ts,
                        "change_type": field,
                        "field": field,
                        "old_value": old_value,
                        "new_value": new_value,
                        "acknowledged": 0,
                    }
                )
    return existing["id"], False, changes


def _load_query_results(conn: Any, query_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT v.*, sr.rank AS result_rank FROM search_results sr
           JOIN vereine v ON v.id = sr.verein_id WHERE sr.query_id = ? ORDER BY sr.rank ASC""",
        (query_id,),
    ).fetchall()
    watched = _watch_ids(conn)
    out = []
    for row in rows:
        item = _verein_to_dict(row, watched=row["id"] in watched)
        item["rank"] = row["result_rank"]
        out.append(item)
    return out


# ── Suche ───────────────────────────────────────────────────────────────────

def perform_search(
    payload: dict[str, Any],
    *,
    refresh: bool = False,
    source: str = "user",
    client: portal.PortalClient | None = None,
) -> dict[str, Any]:
    params = normalize_params(payload)
    refresh = bool(refresh or payload.get("refresh"))
    key = cache_key(params)
    params_json = json.dumps(params, ensure_ascii=False)
    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    with db.db() as conn:
        ttl_hours = get_int_setting(conn, "cache_ttl_hours", config.DEFAULT_CACHE_TTL_HOURS)
        if not refresh:
            cached = conn.execute(
                "SELECT * FROM search_queries WHERE cache_key = ? AND source != 'demo' ORDER BY fetched_at DESC, id DESC LIMIT 1",
                (key,),
            ).fetchone()
            if cached is not None:
                try:
                    age = now - parse_iso(cached["fetched_at"])
                except ValueError:
                    age = timedelta(days=999)
                if age <= timedelta(hours=ttl_hours):
                    results = _load_query_results(conn, cached["id"])
                    conn.execute(
                        "INSERT INTO search_events(ts, q, params_json, cached, result_count, source) VALUES (?, ?, ?, 1, ?, ?)",
                        (ts, params["q"], params_json, cached["total_count"], source),
                    )
                    return {
                        "params": params,
                        "results": results,
                        "total_count": cached["total_count"],
                        "total_is_exact": not bool(cached["truncated"]),
                        "truncated": bool(cached["truncated"]),
                        "cached": True,
                        "fetched_at": cached["fetched_at"],
                        "query_id": cached["id"],
                        "quota": _quota_status(conn, now),
                    }

        quota = _quota_status(conn, now)
        if quota["remaining"] <= 0:
            raise QuotaExceeded(quota)

    live_client = client or portal.PortalClient()
    started = time.monotonic()
    parsed: dict[str, Any] | None = None
    error: Exception | None = None
    try:
        parsed = live_client.search(params)
    except Exception as exc:  # PortalError oder unerwarteter Fehler
        error = exc
    duration_ms = int((time.monotonic() - started) * 1000)
    log_status = 200 if error is None else 0
    log_detail = (
        f"results={len(parsed.get('results', []))} total={parsed.get('total_count', 0)} truncated={parsed.get('truncated', False)}"
        if error is None
        else str(error)[:300]
    )

    with db.db() as conn:
        conn.execute(
            "INSERT INTO api_requests(ts, kind, status, duration_ms, detail) VALUES (?, 'portal_search', ?, ?, ?)",
            (ts, log_status, duration_ms, log_detail),
        )
    if error is not None:
        if isinstance(error, portal.PortalError):
            raise error
        raise portal.PortalUnavailableError(f"Unerwarteter Fehler bei der Portalabfrage: {error}") from error

    assert parsed is not None
    results_raw = parsed.get("results", [])
    total_count = int(parsed.get("total_count", len(results_raw)))
    truncated = bool(parsed.get("truncated", False))
    with db.db() as conn:
        cur = conn.execute(
            "INSERT INTO search_queries(cache_key, params_json, total_count, truncated, fetched_at, source) VALUES (?, ?, ?, ?, ?, 'portal')",
            (key, params_json, total_count, 1 if truncated else 0, ts),
        )
        query_id = cur.lastrowid
        for rank, raw in enumerate(results_raw):
            verein_id, _, _ = _upsert_verein(conn, raw, ts)
            conn.execute(
                "INSERT OR IGNORE INTO search_results(query_id, verein_id, rank) VALUES (?, ?, ?)",
                (query_id, verein_id, rank),
            )
        conn.execute(
            "INSERT INTO search_events(ts, q, params_json, cached, result_count, source) VALUES (?, ?, ?, 0, ?, ?)",
            (ts, params["q"], params_json, total_count, source),
        )
        results = _load_query_results(conn, query_id)
        return {
            "params": params,
            "results": results,
            "total_count": total_count,
            "total_is_exact": bool(parsed.get("total_is_exact", not truncated)),
            "truncated": truncated,
            "cached": False,
            "fetched_at": ts,
            "query_id": query_id,
            "quota": _quota_status(conn, now),
        }


# ── Vereinsprofil, Notizen ──────────────────────────────────────────────────

def get_verein(verein_id: int) -> dict[str, Any] | None:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM vereine WHERE id = ?", (verein_id,)).fetchone()
        if row is None:
            return None
        watched = conn.execute("SELECT 1 FROM watchlist WHERE verein_id = ?", (verein_id,)).fetchone() is not None
        note_row = conn.execute("SELECT * FROM notes WHERE verein_id = ?", (verein_id,)).fetchone()
        watch = conn.execute("SELECT * FROM watchlist WHERE verein_id = ?", (verein_id,)).fetchone()
        changes = conn.execute(
            "SELECT * FROM changes WHERE verein_id = ? ORDER BY detected_at DESC, id DESC LIMIT 100", (verein_id,)
        ).fetchall()
        snapshots = conn.execute(
            "SELECT COUNT(*) AS c FROM verein_snapshots WHERE verein_id = ?", (verein_id,)
        ).fetchone()["c"]
        data = _verein_to_dict(row, watched=watched)
        data["note"] = note_row["note"] if note_row else ""
        data["tags"] = load_json(note_row["tags_json"], []) if note_row else []
        data["watch"] = dict(watch) if watch else None
        data["changes"] = [dict(c) for c in changes]
        data["snapshots"] = snapshots
        details_row = conn.execute("SELECT * FROM verein_details WHERE verein_id = ?", (verein_id,)).fetchone()
        if details_row is not None:
            data["details"] = load_json(details_row["details_json"], {})
            data["details_fetched_at"] = details_row["fetched_at"]
            data["details_filename"] = details_row["filename"]
        else:
            data["details"] = None
            data["details_fetched_at"] = None
            data["details_filename"] = ""
        return data


# ── Registerdetails (Strukturierter Registerinhalt / SI) ────────────────────

def _details_response(
    row: Any, details_data: dict[str, Any], fetched_at: str, filename: str, cached: bool, quota: dict[str, Any]
) -> dict[str, Any]:
    return {
        "verein_id": row["id"],
        "details": details_data,
        "fetched_at": fetched_at,
        "filename": filename,
        "cached": cached,
        "quota": quota,
    }


def fetch_verein_details(
    verein_id: int,
    *,
    refresh: bool = False,
    client: portal.PortalClient | None = None,
) -> dict[str, Any]:
    """Lädt den Strukturierten Registerinhalt (SI-XML) eines Vereins und cached ihn."""
    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    with db.db() as conn:
        row = conn.execute("SELECT * FROM vereine WHERE id = ?", (verein_id,)).fetchone()
        if row is None:
            raise LookupError("Verein nicht gefunden.")
        if row["is_demo"]:
            raise SearchValidationError("Für Demo-Datensätze stehen keine Registerdetails zur Verfügung.")
        cached_row = conn.execute("SELECT * FROM verein_details WHERE verein_id = ?", (verein_id,)).fetchone()
        if cached_row is not None and not refresh:
            try:
                age = now - parse_iso(cached_row["fetched_at"])
            except ValueError:
                age = timedelta(days=999)
            if age <= timedelta(hours=config.DEFAULT_DETAILS_TTL_HOURS):
                return _details_response(
                    row,
                    load_json(cached_row["details_json"], {}),
                    cached_row["fetched_at"],
                    cached_row["filename"],
                    True,
                    _quota_status(conn, now),
                )
        quota = _quota_status(conn, now)
        if quota["remaining"] < config.DETAIL_QUOTA_COST:
            raise QuotaExceeded(quota)

    if not row["name"] or not row["court"] or not row["register_number"]:
        raise SearchValidationError("Für diesen Eintrag fehlen Name, Gericht oder Registernummer.")

    court_code = portal.court_code_for(row["court"])
    params = normalize_params(
        {
            "q": row["name"],
            "mode": "all",
            "include_deleted": True,
            "state": row["state"] if row["state"] in portal.STATES else "",
            "court": court_code,
            "page_size": 100,
        }
    )

    live_client = client or portal.PortalClient()
    started = time.monotonic()
    document: dict[str, Any] | None = None
    parsed_details: dict[str, Any] | None = None
    error: Exception | None = None
    try:
        document = live_client.fetch_document(params, row["court"], row["register_number"], "SI")
        parsed_details = details.parse_si_xml(document["content"])
        if not parsed_details.get("name") and not parsed_details.get("entries"):
            raise portal.PortalFormatError("Der Registerinhalt (SI) enthielt keine verwertbaren Angaben.")
    except ValueError as exc:
        error = portal.PortalFormatError(str(exc))
    except Exception as exc:
        error = exc
    duration_ms = int((time.monotonic() - started) * 1000)
    filename = (document or {}).get("filename", "") or f"SI_{row['register_number'].replace(' ', '_')}.xml"
    log_status = 200 if error is None else 0
    log_detail = (
        f"doc=SI officers={len((parsed_details or {}).get('officers', []))} entries={len((parsed_details or {}).get('entries', []))}"
        if error is None
        else str(error)[:300]
    )
    with db.db() as conn:
        conn.execute(
            "INSERT INTO api_requests(ts, kind, status, duration_ms, detail) VALUES (?, 'portal_detail', ?, ?, ?)",
            (ts, log_status, duration_ms, log_detail),
        )
    if error is not None:
        if isinstance(error, portal.PortalError):
            raise error
        raise portal.PortalUnavailableError(f"Unerwarteter Fehler beim Abruf der Registerdetails: {error}") from error

    assert parsed_details is not None
    with db.db() as conn:
        conn.execute(
            """INSERT INTO verein_details(verein_id, fetched_at, source, filename, details_json)
               VALUES (?, ?, 'SI', ?, ?)
               ON CONFLICT(verein_id) DO UPDATE SET fetched_at = excluded.fetched_at,
                   source = excluded.source, filename = excluded.filename, details_json = excluded.details_json""",
            (verein_id, ts, filename, json.dumps(parsed_details, ensure_ascii=False)),
        )
        return _details_response(row, parsed_details, ts, filename, False, _quota_status(conn, now))


def update_notes(verein_id: int, note: str, tags: list[str] | None) -> dict[str, Any] | None:
    clean_tags: list[str] = []
    for tag in tags or []:
        t = re.sub(r"\s+", " ", str(tag)).strip()[:30]
        if t and t not in clean_tags:
            clean_tags.append(t)
        if len(clean_tags) >= 20:
            break
    note_clean = (note or "").strip()[:5000]
    with db.db() as conn:
        exists = conn.execute("SELECT 1 FROM vereine WHERE id = ?", (verein_id,)).fetchone()
        if not exists:
            return None
        conn.execute(
            """INSERT INTO notes(verein_id, note, tags_json, updated_at) VALUES (?, ?, ?, ?)
               ON CONFLICT(verein_id) DO UPDATE SET note = excluded.note, tags_json = excluded.tags_json, updated_at = excluded.updated_at""",
            (verein_id, note_clean, json.dumps(clean_tags, ensure_ascii=False), utcnow()),
        )
    return get_verein(verein_id)


# ── Watchlist & Änderungen ──────────────────────────────────────────────────

def add_watchlist(verein_id: int) -> dict[str, Any]:
    with db.db() as conn:
        row = conn.execute("SELECT id FROM vereine WHERE id = ?", (verein_id,)).fetchone()
        if row is None:
            raise LookupError("Verein nicht gefunden.")
        interval_h = get_int_setting(conn, "watch_interval_hours", config.DEFAULT_WATCH_INTERVAL_HOURS)
        now = datetime.now(timezone.utc)
        next_check = (now + timedelta(hours=interval_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            "INSERT OR IGNORE INTO watchlist(verein_id, created_at, last_checked_at, next_check_at, active) VALUES (?, ?, NULL, ?, 1)",
            (verein_id, now.strftime("%Y-%m-%dT%H:%M:%SZ"), next_check),
        )
        watch = conn.execute("SELECT * FROM watchlist WHERE verein_id = ?", (verein_id,)).fetchone()
        return dict(watch)


def remove_watchlist(verein_id: int) -> bool:
    with db.db() as conn:
        cur = conn.execute("DELETE FROM watchlist WHERE verein_id = ?", (verein_id,))
        return cur.rowcount > 0


def list_watchlist() -> list[dict[str, Any]]:
    with db.db() as conn:
        rows = conn.execute(
            """SELECT v.*, w.created_at AS w_created_at, w.last_checked_at AS w_last_checked_at,
                      w.next_check_at AS w_next_check_at, w.active AS w_active
               FROM watchlist w JOIN vereine v ON v.id = w.verein_id
               ORDER BY (SELECT COUNT(*) FROM changes ch WHERE ch.verein_id = v.id AND ch.acknowledged = 0) DESC,
                        v.name COLLATE NOCASE ASC"""
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _verein_to_dict(row, watched=True)
            item["watch"] = {
                "created_at": row["w_created_at"],
                "last_checked_at": row["w_last_checked_at"],
                "next_check_at": row["w_next_check_at"],
                "active": bool(row["w_active"]),
            }
            item["changes_open"] = conn.execute(
                "SELECT COUNT(*) AS c FROM changes WHERE verein_id = ? AND acknowledged = 0", (row["id"],)
            ).fetchone()["c"]
            out.append(item)
        return out


def _record_watch_check(conn: Any, verein_id: int, ok: bool = True) -> None:
    interval_h = get_int_setting(conn, "watch_interval_hours", config.DEFAULT_WATCH_INTERVAL_HOURS)
    now = datetime.now(timezone.utc)
    next_check = (now + timedelta(hours=interval_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if ok:
        conn.execute(
            "UPDATE watchlist SET last_checked_at = ?, next_check_at = ? WHERE verein_id = ?",
            (now.strftime("%Y-%m-%dT%H:%M:%SZ"), next_check, verein_id),
        )
    else:
        # Bei Fehlern etwas später erneut versuchen (15 Minuten Backoff)
        retry = (now + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute("UPDATE watchlist SET next_check_at = ? WHERE verein_id = ?", (retry, verein_id))


def check_watchlist_verein(verein_id: int, client: portal.PortalClient | None = None) -> dict[str, Any]:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM vereine WHERE id = ?", (verein_id,)).fetchone()
    if row is None:
        raise LookupError("Verein nicht gefunden.")
    params = normalize_params(
        {
            "q": row["name"],
            "mode": "all",
            "include_deleted": True,
            "state": row["state"] if row["state"] in portal.STATES else "",
            "page_size": 100,
        }
    )
    started = utcnow()
    try:
        result = perform_search(params, refresh=True, source="watchlist", client=client)
    except QuotaExceeded:
        raise
    except Exception:
        with db.db() as conn:
            _record_watch_check(conn, verein_id, ok=False)
        raise

    with db.db() as conn:
        key = identity_key(row["court"], row["register_number"])
        found = any(r.get("identity_key") == key for r in result["results"])
        changes = conn.execute(
            "SELECT * FROM changes WHERE verein_id = ? AND detected_at >= ? ORDER BY id ASC",
            (verein_id, started),
        ).fetchall()
        _record_watch_check(conn, verein_id, ok=True)
        return {
            "verein_id": verein_id,
            "found": found,
            "changes": [dict(c) for c in changes],
            "checked_at": started,
            "quota": result["quota"],
        }


def process_watchlist_due(
    client: portal.PortalClient | None = None, max_items: int = 2
) -> list[dict[str, Any]]:
    now = utcnow()
    with db.db() as conn:
        due = conn.execute(
            """SELECT verein_id FROM watchlist WHERE active = 1
               AND (next_check_at IS NULL OR next_check_at <= ?)
               ORDER BY next_check_at IS NOT NULL, next_check_at ASC LIMIT ?""",
            (now, max_items),
        ).fetchall()
    processed: list[dict[str, Any]] = []
    for row in due:
        verein_id = row["verein_id"]
        try:
            res = check_watchlist_verein(verein_id, client=client)
            processed.append({"verein_id": verein_id, "ok": True, "changes": len(res["changes"]), "found": res["found"]})
        except QuotaExceeded:
            processed.append({"verein_id": verein_id, "ok": False, "error": "quota"})
            break
        except Exception as exc:
            processed.append({"verein_id": verein_id, "ok": False, "error": str(exc)})
            with db.db() as conn:
                _record_watch_check(conn, verein_id, ok=False)
    return processed


def _change_to_dict(row: Any) -> dict[str, Any]:
    d = {
        "id": row["id"],
        "verein_id": row["verein_id"],
        "detected_at": row["detected_at"],
        "change_type": row["change_type"],
        "field": row["field"],
        "old_value": row["old_value"],
        "new_value": row["new_value"],
        "acknowledged": bool(row["acknowledged"]),
    }
    keys = row.keys()
    if "verein_name" in keys:
        d["verein_name"] = row["verein_name"]
    if "verein_court" in keys:
        d["verein_court"] = row["verein_court"]
    if "verein_register_number" in keys:
        d["verein_register_number"] = row["verein_register_number"]
    return d


def list_changes(limit: int = 100, unacknowledged_only: bool = False) -> list[dict[str, Any]]:
    limit = max(1, min(500, int(limit)))
    where = "WHERE ch.acknowledged = 0" if unacknowledged_only else ""
    with db.db() as conn:
        rows = conn.execute(
            f"""SELECT ch.*, v.name AS verein_name, v.court AS verein_court,
                       v.register_number AS verein_register_number
                FROM changes ch JOIN vereine v ON v.id = ch.verein_id {where}
                ORDER BY ch.detected_at DESC, ch.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return [_change_to_dict(r) for r in rows]


def acknowledge_change(change_id: int) -> bool:
    with db.db() as conn:
        cur = conn.execute("UPDATE changes SET acknowledged = 1 WHERE id = ?", (change_id,))
        return cur.rowcount > 0


def acknowledge_all_changes() -> int:
    with db.db() as conn:
        cur = conn.execute("UPDATE changes SET acknowledged = 1 WHERE acknowledged = 0")
        return cur.rowcount


# ── Statistiken ─────────────────────────────────────────────────────────────

def _cutoff(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def stats_overview(days: int = 30) -> dict[str, Any]:
    days = max(1, min(3650, int(days)))
    cutoff = _cutoff(days)
    with db.db() as conn:
        s = conn.execute(
            """SELECT COUNT(*) AS total, COALESCE(SUM(cached), 0) AS cached,
                      COALESCE(SUM(CASE WHEN cached = 0 THEN 1 ELSE 0 END), 0) AS live,
                      COALESCE(SUM(result_count), 0) AS summed_results
               FROM search_events WHERE ts >= ?""",
            (cutoff,),
        ).fetchone()
        vereine_total = conn.execute("SELECT COUNT(*) AS c FROM vereine").fetchone()["c"]
        vereine_new = conn.execute("SELECT COUNT(*) AS c FROM vereine WHERE first_seen >= ?", (cutoff,)).fetchone()["c"]
        watchlist_total = conn.execute("SELECT COUNT(*) AS c FROM watchlist").fetchone()["c"]
        changes_total = conn.execute("SELECT COUNT(*) AS c FROM changes").fetchone()["c"]
        changes_open = conn.execute("SELECT COUNT(*) AS c FROM changes WHERE acknowledged = 0").fetchone()["c"]
        requests_24h = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN status = 200 THEN 1 ELSE 0 END), 0) AS ok FROM api_requests WHERE ts >= ?",
            (_cutoff(1),),
        ).fetchone()
        recent_changes = conn.execute(
            """SELECT ch.*, v.name AS verein_name, v.court AS verein_court,
                      v.register_number AS verein_register_number
               FROM changes ch JOIN vereine v ON v.id = ch.verein_id
               ORDER BY ch.detected_at DESC, ch.id DESC LIMIT 8"""
        ).fetchall()
        recent_searches = conn.execute("SELECT * FROM search_events ORDER BY id DESC LIMIT 8").fetchall()
        top_terms = conn.execute(
            """SELECT COALESCE(NULLIF(q, ''), '[Ort/Gericht]') AS term, COUNT(*) AS count FROM search_events
               WHERE ts >= ? AND source != 'watchlist'
               GROUP BY lower(COALESCE(NULLIF(q, ''), '[Ort/Gericht]')) ORDER BY count DESC, term ASC LIMIT 8""",
            (cutoff,),
        ).fetchall()
        demo_seeded = get_setting(conn, "demo_seeded", "0") == "1"
        quota = _quota_status(conn)
    searches_total = int(s["total"])
    return {
        "range_days": days,
        "searches_total": searches_total,
        "searches_cached": int(s["cached"]),
        "searches_live": int(s["live"]),
        "cache_hit_rate": round((int(s["cached"]) / searches_total * 100), 1) if searches_total else 0.0,
        "summed_results": int(s["summed_results"]),
        "vereine_total": vereine_total,
        "vereine_new": vereine_new,
        "watchlist_total": watchlist_total,
        "changes_total": changes_total,
        "changes_open": changes_open,
        "quota": quota,
        "portal_requests_24h": int(requests_24h["total"]),
        "portal_errors_24h": int(requests_24h["total"]) - int(requests_24h["ok"]),
        "top_terms": [{"term": r["term"], "count": r["count"]} for r in top_terms],
        "recent_changes": [_change_to_dict(r) for r in recent_changes],
        "recent_searches": [
            {
                "id": r["id"],
                "ts": r["ts"],
                "q": r["q"],
                "cached": bool(r["cached"]),
                "result_count": r["result_count"],
                "source": r["source"],
            }
            for r in recent_searches
        ],
        "demo_seeded": demo_seeded,
    }


_BREAKDOWN_COLUMNS = {
    "state": ("state", 16, "Bundesland"),
    "court": ("court", 12, "Registergericht"),
    "status": ("status", 10, "Status"),
    "city": ("seat", 12, "Sitz"),
}


def stats_breakdown(dimension: str) -> dict[str, Any]:
    if dimension not in _BREAKDOWN_COLUMNS:
        raise SearchValidationError("Unbekannte Auswertungsdimension.")
    column, limit, label = _BREAKDOWN_COLUMNS[dimension]
    with db.db() as conn:
        rows = conn.execute(
            f"""SELECT COALESCE(NULLIF(TRIM({column}), ''), 'Unbekannt') AS label, COUNT(*) AS value
                FROM vereine GROUP BY label ORDER BY value DESC, label ASC LIMIT ?""",
            (limit,),
        ).fetchall()
    return {
        "dimension": dimension,
        "title": label,
        "items": [{"label": r["label"], "value": r["value"]} for r in rows],
    }


def stats_timeseries(days: int = 30) -> dict[str, Any]:
    days = max(1, min(365, int(days)))
    today = datetime.now(timezone.utc).date()
    start_day = today - timedelta(days=days - 1)
    cutoff = start_day.strftime("%Y-%m-%dT00:00:00Z")
    dates = [(start_day + timedelta(days=i)).isoformat() for i in range(days)]
    with db.db() as conn:
        searches = {
            r["d"]: r
            for r in conn.execute(
                """SELECT substr(ts, 1, 10) AS d, COUNT(*) AS total,
                          SUM(CASE WHEN cached = 0 THEN 1 ELSE 0 END) AS live
                   FROM search_events WHERE ts >= ? GROUP BY d""",
                (cutoff,),
            ).fetchall()
        }
        new_vereine = {
            r["d"]: r["c"]
            for r in conn.execute(
                "SELECT substr(first_seen, 1, 10) AS d, COUNT(*) AS c FROM vereine WHERE first_seen >= ? GROUP BY d",
                (cutoff,),
            ).fetchall()
        }
        changes = {
            r["d"]: r["c"]
            for r in conn.execute(
                "SELECT substr(detected_at, 1, 10) AS d, COUNT(*) AS c FROM changes WHERE detected_at >= ? GROUP BY d",
                (cutoff,),
            ).fetchall()
        }
    series = []
    for d in dates:
        s = searches.get(d)
        series.append(
            {
                "date": d,
                "searches": int(s["total"]) if s else 0,
                "live_searches": int(s["live"] or 0) if s else 0,
                "vereine_new": int(new_vereine.get(d, 0)),
                "changes": int(changes.get(d, 0)),
            }
        )
    return {"range_days": days, "series": series}


def search_history(limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(500, int(limit)))
    with db.db() as conn:
        rows = conn.execute("SELECT * FROM search_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [
        {
            "id": r["id"],
            "ts": r["ts"],
            "q": r["q"],
            "params": load_json(r["params_json"], {}),
            "cached": bool(r["cached"]),
            "result_count": r["result_count"],
            "source": r["source"],
        }
        for r in rows
    ]


def list_vereine(q: str = "", limit: int = 200) -> list[dict[str, Any]]:
    limit = max(1, min(500, int(limit or 200)))
    term = (q or "").strip()
    with db.db() as conn:
        if term:
            like = f"%{term.lower()}%"
            rows = conn.execute(
                """SELECT * FROM vereine
                   WHERE lower(name) LIKE ? OR lower(seat) LIKE ? OR lower(register_number) LIKE ?
                   ORDER BY name COLLATE NOCASE LIMIT ?""",
                (like, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM vereine ORDER BY name COLLATE NOCASE LIMIT ?", (limit,)).fetchall()
        watched = _watch_ids(conn)
    return [_verein_to_dict(row, watched=row["id"] in watched) for row in rows]


# ── Einstellungen ───────────────────────────────────────────────────────────

def get_settings() -> dict[str, Any]:
    with db.db() as conn:
        return {
            "quota_per_hour": get_int_setting(conn, "quota_per_hour", config.DEFAULT_QUOTA_PER_HOUR),
            "cache_ttl_hours": get_int_setting(conn, "cache_ttl_hours", config.DEFAULT_CACHE_TTL_HOURS),
            "watch_interval_hours": get_int_setting(conn, "watch_interval_hours", config.DEFAULT_WATCH_INTERVAL_HOURS),
            "demo_seeded": get_setting(conn, "demo_seeded", "0") == "1",
            "max_quota_per_hour": config.MAX_QUOTA_PER_HOUR,
            "version": config.VERSION,
        }


def update_settings(payload: dict[str, Any]) -> dict[str, Any]:
    with db.db() as conn:
        if payload.get("quota_per_hour") is not None:
            try:
                value = int(payload["quota_per_hour"])
            except (TypeError, ValueError):
                raise SearchValidationError("Quota muss eine Zahl sein.")
            if not 1 <= value <= config.MAX_QUOTA_PER_HOUR:
                raise SearchValidationError(
                    f"Quota muss zwischen 1 und {config.MAX_QUOTA_PER_HOUR} liegen (Nutzungsordnung: max. 60 Abrufe/Stunde)."
                )
            set_setting(conn, "quota_per_hour", value)
        if payload.get("cache_ttl_hours") is not None:
            try:
                value = int(payload["cache_ttl_hours"])
            except (TypeError, ValueError):
                raise SearchValidationError("Cache-TTL muss eine Zahl sein.")
            if not 1 <= value <= 168:
                raise SearchValidationError("Cache-TTL muss zwischen 1 und 168 Stunden liegen.")
            set_setting(conn, "cache_ttl_hours", value)
        if payload.get("watch_interval_hours") is not None:
            try:
                value = int(payload["watch_interval_hours"])
            except (TypeError, ValueError):
                raise SearchValidationError("Watchlist-Intervall muss eine Zahl sein.")
            if not 1 <= value <= 168:
                raise SearchValidationError("Watchlist-Intervall muss zwischen 1 und 168 Stunden liegen.")
            set_setting(conn, "watch_interval_hours", value)
            now = datetime.now(timezone.utc)
            conn.execute(
                "UPDATE watchlist SET next_check_at = ?",
                ((now + timedelta(hours=value)).strftime("%Y-%m-%dT%H:%M:%SZ"),),
            )
    return get_settings()


def system_status() -> dict[str, Any]:
    with db.db() as conn:
        quota = _quota_status(conn)
        counts = {
            "vereine": conn.execute("SELECT COUNT(*) AS c FROM vereine").fetchone()["c"],
            "watchlist": conn.execute("SELECT COUNT(*) AS c FROM watchlist").fetchone()["c"],
            "changes_open": conn.execute("SELECT COUNT(*) AS c FROM changes WHERE acknowledged = 0").fetchone()["c"],
            "snapshots": conn.execute("SELECT COUNT(*) AS c FROM verein_snapshots").fetchone()["c"],
            "zufi_cache": conn.execute("SELECT COUNT(*) AS c FROM zufi_cache").fetchone()["c"],
        }
        last_req = conn.execute(
            "SELECT ts, status, duration_ms, detail FROM api_requests ORDER BY id DESC LIMIT 1"
        ).fetchone()
        try:
            db_bytes = config.DB_PATH.stat().st_size
        except OSError:
            db_bytes = 0
        return {
            "version": config.VERSION,
            "quota": quota,
            "counts": counts,
            "db_bytes": db_bytes,
            "last_portal_request": dict(last_req) if last_req else None,
            "portal_base": config.PORTAL_BASE,
            "zufi_base": config.ZUFI_BASE,
            "demo_seeded": get_setting(conn, "demo_seeded", "0") == "1",
        }


# ── Export ──────────────────────────────────────────────────────────────────

def export_data(kind: str, fmt: str = "csv") -> tuple[str, str, list[dict[str, Any]]]:
    """Liefert (filename, mimetype, items)."""
    if kind not in ("vereine", "watchlist", "changes"):
        raise SearchValidationError("Unbekannter Export-Typ.")
    if fmt not in ("csv", "json"):
        raise SearchValidationError("Unbekanntes Export-Format.")
    with db.db() as conn:
        if kind == "vereine":
            rows = conn.execute("SELECT * FROM vereine ORDER BY name COLLATE NOCASE").fetchall()
            items = []
            for row in rows:
                item = _verein_to_dict(row)
                item["identity_key"] = row["identity_key"]
                items.append(item)
        elif kind == "watchlist":
            items = list_watchlist()
        else:
            items = list_changes(limit=500)
    return f"vereinsradar-{kind}.{fmt}", ("text/csv; charset=utf-8" if fmt == "csv" else "application/json"), items


def items_to_csv(items: list[dict[str, Any]]) -> str:
    if not items:
        return ""
    fieldnames: list[str] = []
    for item in items:
        for key in item.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for item in items:
        row = {}
        for key in fieldnames:
            value = item.get(key)
            row[key] = json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
        writer.writerow(row)
    return buffer.getvalue()


# ── Demo ────────────────────────────────────────────────────────────────────

def seed_demo() -> dict:
    return demo.seed_demo()


def clear_demo() -> dict:
    demo.clear_demo()
    return {"cleared": True}


def stats_dashboard(days: int = 30) -> dict[str, Any]:
    breakdowns = {
        dim: stats_breakdown(dim)["items"]
        for dim in ("state", "court", "status", "city")
    }
    return {
        "overview": stats_overview(days),
        "timeseries": stats_timeseries(min(days, 365)),
        "breakdowns": breakdowns,
        "meta": {
            "state": "Bundesland",
            "court": "Registergericht",
            "status": "Status",
            "city": "Sitz",
        },
    }
