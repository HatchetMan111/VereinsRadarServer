"""Optionale Demo-Daten (klar gekennzeichnet mit is_demo=1 / source='demo')."""
from __future__ import annotations

import json
from datetime import timedelta

from . import db
from .db import utcnow

# (Name, Sitz, Bundesland, Gericht, Registernummer, Status, Historie)
_DEMO_VEREINE: list[tuple[str, str, str, str, str, str, list[tuple[str, str]]]] = [
    ("Nordlicht Seglerverein e.V.", "Hamburg", "Hamburg", "Amtsgericht Hamburg", "VR 4182", "aktuell", []),
    ("Elbtal Sportfreunde e.V.", "Hamburg", "Hamburg", "Amtsgericht Hamburg", "VR 5210", "aktuell", [("Elbtal Sportclub e.V.", "Hamburg")]),
    ("Hanseatischer Kulturverein e.V.", "Hamburg", "Hamburg", "Amtsgericht Hamburg", "VR 3391", "aktuell", []),
    ("Isarwerk Schützenverein e.V.", "München", "Bayern", "Amtsgericht München", "VR 2451", "aktuell", []),
    ("Alpenblick Wanderfreunde e.V.", "München", "Bayern", "Amtsgericht München", "VR 8812", "aktuell", []),
    ("Franken Heimatverein e.V.", "Nürnberg", "Bayern", "Amtsgericht Nürnberg", "VR 3109", "gelöscht", []),
    ("Spreeufer Musikverein e.V.", "Berlin", "Berlin", "Amtsgericht Charlottenburg", "VR 20541", "aktuell", []),
    ("Kiez Nachbarschaftshilfe e.V.", "Berlin", "Berlin", "Amtsgericht Charlottenburg", "VR 19842", "aktuell", []),
    ("Oderland Angelverein e.V.", "Potsdam", "Brandenburg", "Amtsgericht Potsdam", "VR 3122", "aktuell", []),
    ("Weser Werft Sportclub e.V.", "Bremen", "Bremen", "Amtsgericht Bremen", "VR 3188", "aktuell", []),
    ("Main Finance Förderverein e.V.", "Frankfurt am Main", "Hessen", "Amtsgericht Frankfurt am Main", "VR 6132", "aktuell", []),
    ("Taunus Pflegeverein e.V.", "Wiesbaden", "Hessen", "Amtsgericht Wiesbaden", "VR 2911", "gelöscht", [("Taunus Seniorenhilfe e.V.", "Wiesbaden")]),
    ("Rügen Touristikverein e.V.", "Stralsund", "Mecklenburg-Vorpommern", "Amtsgericht Stralsund", "VR 1182", "aktuell", []),
    ("Leine Kulturforum e.V.", "Hannover", "Niedersachsen", "Amtsgericht Hannover", "VR 2104", "aktuell", []),
    ("Emsland Heimatbund e.V.", "Osnabrück", "Niedersachsen", "Amtsgericht Osnabrück", "VR 2109", "aktuell", []),
    ("Rheinland Energie Initiative e.V.", "Düsseldorf", "Nordrhein-Westfalen", "Amtsgericht Düsseldorf", "VR 7722", "aktuell", []),
    ("Ruhr Werkstoff Förderverein e.V.", "Essen", "Nordrhein-Westfalen", "Amtsgericht Essen", "VR 1893", "aktuell", [("Ruhr Werkstoff e.V.", "Essen"), ("Ruhr Werkstoff Förderverein e.V.", "Bochum")]),
    ("Kölner Dom Chorverein e.V.", "Köln", "Nordrhein-Westfalen", "Amtsgericht Köln", "VR 4412", "aktuell", []),
    ("Westfalen Handwerkerverein e.V.", "Münster", "Nordrhein-Westfalen", "Amtsgericht Münster", "VR 4401", "aktuell", []),
    ("Rheinpfalz Weinfreunde e.V.", "Mainz", "Rheinland-Pfalz", "Amtsgericht Mainz", "VR 2210", "aktuell", []),
    ("Saar Kulturverein e.V.", "Saarbrücken", "Saarland", "Amtsgericht Saarbrücken", "VR 1053", "aktuell", []),
    ("Elbe Flugmodellverein e.V.", "Dresden", "Sachsen", "Amtsgericht Dresden", "VR 3312", "aktuell", []),
    ("Sachsen Naturschutzverein e.V.", "Leipzig", "Sachsen", "Amtsgericht Leipzig", "VR 2891", "gelöscht", []),
    ("Saale Möbel Förderverein e.V.", "Halle", "Sachsen-Anhalt", "Amtsgericht Halle", "VR 2210", "aktuell", []),
    ("Kieler Seglerverein e.V.", "Kiel", "Schleswig-Holstein", "Amtsgericht Kiel", "VR 6401", "aktuell", []),
    ("Thüringen Brauchtumsverein e.V.", "Erfurt", "Thüringen", "Amtsgericht Erfurt", "VR 4410", "aktuell", []),
    ("Neckar Technik Verein e.V.", "Stuttgart", "Baden-Württemberg", "Amtsgericht Stuttgart", "VR 7401", "aktuell", []),
    ("Schwarzwald Trachtenverein e.V.", "Freiburg", "Baden-Württemberg", "Amtsgericht Freiburg", "VR 7022", "aktuell", []),
    ("Donau Ruderverein e.V.", "Ulm", "Baden-Württemberg", "Amtsgericht Ulm", "VR 5531", "aktuell", []),
    ("Tauber Sportgemeinschaft e.V.", "Tauberbischofsheim", "Baden-Württemberg", "Amtsgericht Mannheim", "VR 5600", "aktuell", []),
]

_DEMO_TERMS = ["Sportverein", "Schützenverein", "Musikverein", "Förderverein", "Tauberbischofsheim", "Feuerwehr", "Kulturverein", "Naturfreunde"]

# (Vereinsname, Feld, alt, neu)
_DEMO_CHANGES: list[tuple[str, str, str, str]] = [
    ("Rheinland Energie Initiative e.V.", "seat", "Düsseldorf", "Neuss"),
    ("Schwarzwald Trachtenverein e.V.", "history", "[]", json.dumps([{"name": "Schwarzwald Trachtenverein e.V.", "seat": "Freiburg"}] * 0)),
    ("Franken Heimatverein e.V.", "status", "aktuell", "gelöscht"),
]


def _demo_rows() -> list[dict]:
    rows = []
    for idx, (name, seat, state, court, reg_no, status, history) in enumerate(_DEMO_VEREINE):
        rows.append(
            {
                "identity_key": f"demo|{idx}",
                "name": name,
                "seat": seat,
                "state": state,
                "court": court,
                "register_number": reg_no,
                "register_type": "VR",
                "status": status,
                "documents": ["AD", "CD", "HD"] if idx % 3 else ["AD", "CD"],
                "history": [{"name": n, "seat": s} for n, s in history],
                "is_demo": 1,
            }
        )
    return rows


def clear_demo() -> None:
    with db.db() as conn:
        demo_ids = "SELECT id FROM vereine WHERE is_demo = 1"
        conn.execute(f"DELETE FROM changes WHERE verein_id IN ({demo_ids})")
        conn.execute(f"DELETE FROM notes WHERE verein_id IN ({demo_ids})")
        conn.execute(f"DELETE FROM verein_details WHERE verein_id IN ({demo_ids})")
        conn.execute(f"DELETE FROM watchlist WHERE verein_id IN ({demo_ids})")
        conn.execute(f"DELETE FROM verein_snapshots WHERE verein_id IN ({demo_ids})")
        conn.execute(
            f"DELETE FROM search_results WHERE verein_id IN ({demo_ids}) OR query_id IN (SELECT id FROM search_queries WHERE source = 'demo')"
        )
        conn.execute("DELETE FROM search_queries WHERE source = 'demo'")
        conn.execute("DELETE FROM search_events WHERE source = 'demo'")
        conn.execute("DELETE FROM vereine WHERE is_demo = 1")
        db.set_setting(conn, "demo_seeded", "0")


def seed_demo() -> dict:
    clear_demo()
    now = utcnow()
    base = db.parse_iso(now)
    rows = _demo_rows()
    with db.db() as conn:
        ids: dict[str, int] = {}
        for idx, r in enumerate(rows):
            first_seen = (base - timedelta(days=(idx * 5) % 29)).strftime("%Y-%m-%dT%H:%M:%SZ")
            last_seen = (base - timedelta(days=idx % 5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cur = conn.execute(
                """INSERT INTO vereine(identity_key, name, seat, state, court, register_number, register_type,
                   status, documents_json, history_json, source_url, is_demo, first_seen, last_seen, last_changed)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 1, ?, ?, NULL)""",
                (
                    r["identity_key"],
                    r["name"],
                    r["seat"],
                    r["state"],
                    r["court"],
                    r["register_number"],
                    r["register_type"],
                    r["status"],
                    json.dumps(r["documents"], ensure_ascii=False),
                    json.dumps(r["history"], ensure_ascii=False),
                    first_seen,
                    last_seen,
                ),
            )
            vid = cur.lastrowid
            ids[r["name"]] = vid
            fields = {k: r[k] for k in ("name", "seat", "state", "court", "register_number", "register_type", "status", "documents", "history")}
            conn.execute(
                "INSERT INTO verein_snapshots(verein_id, fetched_at, fields_hash, fields_json) VALUES (?, ?, ?, ?)",
                (vid, first_seen, f"demo-{idx}", json.dumps(fields, ensure_ascii=False, sort_keys=True)),
            )

        # Demo-Suchverlauf (30 Tage) für Dashboard/Auswertung
        for i in range(42):
            day = base - timedelta(days=i % 30, hours=(i * 5) % 24)
            term = _DEMO_TERMS[i % len(_DEMO_TERMS)]
            cached = 1 if i % 5 in (1, 3) else 0
            conn.execute(
                "INSERT INTO search_events(ts, q, params_json, cached, result_count, source) VALUES (?, ?, ?, ?, ?, 'demo')",
                (
                    day.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    term,
                    json.dumps({"q": term, "mode": "all"}),
                    cached,
                    (i * 7) % 13 + 1,
                ),
            )

        # Demo-Watchlist inkl. offener Änderungen
        for name in ("Rheinland Energie Initiative e.V.", "Schwarzwald Trachtenverein e.V.", "Franken Heimatverein e.V."):
            vid = ids.get(name)
            if not vid:
                continue
            conn.execute(
                "INSERT INTO watchlist(verein_id, created_at, last_checked_at, next_check_at, active) VALUES (?, ?, ?, ?, 1)",
                (
                    vid,
                    (base - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    (base - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    (base + timedelta(hours=22)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                ),
            )

        for i, (name, field, old, new) in enumerate(_DEMO_CHANGES):
            if field == "history":
                continue
            vid = ids.get(name)
            if not vid:
                continue
            detected = (base - timedelta(days=i * 3 + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
            conn.execute(
                "INSERT INTO changes(verein_id, detected_at, change_type, field, old_value, new_value, acknowledged) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (vid, detected, field, field, old, new, 1 if i == 2 else 0),
            )
            if field == "seat" and name == "Rheinland Energie Initiative e.V.":
                conn.execute("UPDATE vereine SET seat = ? WHERE id = ?", (new, vid))
            if field == "status" and name == "Franken Heimatverein e.V.":
                conn.execute("UPDATE vereine SET status = ? WHERE id = ?", (new, vid))

        db.set_setting(conn, "demo_seeded", "1")
    return {"seeded": True, "vereine": len(rows), "searches": 42, "watchlist": 3, "changes": 2}
