"""Parser für den Strukturierten Registerinhalt (SI) des Registerportals.

Das Portal liefert auf Klick auf „SI“ eine XML-Datei nach XJustiz
(`nachricht.reg.0400003`, xjustiz_0400_register_3_4.xsd) mit dem aktuellen
Registerinhalt: Rechtsträger, Sitz, Vertretungsregelung, vertretungsberechtigte
Personen, Eintragungstexte, Satzungsdaten, Anzahl und Datum der Eintragungen.

Die öffentlich einsehbare AD-/CD-PDF enthält dieselben Angaben in Textform;
das SI-XML ist maschinenlesbar und wird hier namespace-agnostisch geparst.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

LEGAL_FORM_LABELS = {
    "211000": "eingetragener Verein (e.V.)",
}

COLUMN_LABELS = {
    "4": "Satzung",
    "5": "Sonstige Rechtsverhältnisse / Bemerkungen",
    "1": "Name",
    "2": "Sitz",
    "3": "Vertretung",
}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(el: ET.Element | None, *names: str) -> ET.Element | None:
    cur = el
    for name in names:
        if cur is None:
            return None
        nxt = None
        for child in cur:
            if _local(child.tag) == name:
                nxt = child
                break
        cur = nxt
    return cur


def _text(el: ET.Element | None, *names: str) -> str:
    node = _find(el, *names) if names else el
    if node is None or node.text is None:
        return ""
    return " ".join(node.text.split())


def _all_texts(el: ET.Element | None) -> str:
    if el is None:
        return ""
    parts: list[str] = []
    for node in el.iter():
        if node is el:
            continue
        t = " ".join((node.text or "").split())
        if t and t not in parts:
            parts.append(t)
    return " ".join(parts)


def parse_si_xml(content: bytes) -> dict[str, Any]:
    """Parst den Strukturierten Registerinhalt (SI) und liefert ein kompaktes Dict."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"Ungültiges SI-XML: {exc}") from exc

    fach = _find(root, "fachdatenRegister")
    basis = _find(fach, "basisdatenRegister")
    auszug = _find(fach, "auszug")

    rechttraeger = _find(basis, "rechtstraeger")
    name = _text(rechttraeger, "bezeichnung", "bezeichnung.aktuell") or _text(
        rechttraeger, "bezeichnung", "bezeichnung.frueher"
    )
    seat = _text(rechttraeger, "sitz", "ort")
    legal_form_code = _text(rechttraeger, "angabenZurRechtsform", "rechtsform", "code") or _text(
        rechttraeger, "angabenZurRechtsform", "rechtsform"
    )
    legal_form = LEGAL_FORM_LABELS.get(legal_form_code, f"Rechtsform (Code {legal_form_code})" if legal_form_code else "")

    representation_rule = _all_texts(_find(basis, "vertretung", "allgemeineVertretungsregelung"))
    special_rule = _all_texts(_find(basis, "vertretung", "besondereVertretungsbefugnis"))

    # Vertretungsberechtigte Personen (natürliche Personen in den Beteiligungen)
    officers: list[dict[str, Any]] = []
    grunddaten = _find(root, "grunddaten")
    if grunddaten is not None:
        for beteiligung in grunddaten.iter():
            if _local(beteiligung.tag) != "beteiligung":
                continue
            person = _find(beteiligung, "beteiligter", "auswahl_beteiligter", "natuerlichePerson")
            if person is None:
                continue
            first = _text(person, "vollerName", "vorname")
            last = _text(person, "vollerName", "nachname")
            full_name = " ".join(part for part in (first, last) if part) or _text(person, "vollerName")
            if not full_name:
                continue
            role_code = _text(beteiligung, "rolle", "rollenbezeichnung", "code")
            officer = {
                "name": full_name,
                "first_name": first,
                "last_name": last,
                "birth_date": _text(person, "geburt", "geburtsdatum"),
                "city": _text(person, "anschrift", "ort") or _text(person, "wohnsitz", "ort"),
                "role_code": role_code,
            }
            # Duplikate (dieselbe Person in mehreren Rollen) vermeiden
            if not any(o["name"] == officer["name"] and o["birth_date"] == officer["birth_date"] for o in officers):
                officers.append(officer)

    entries: list[dict[str, Any]] = []
    if auszug is not None:
        for node in auszug:
            if _local(node.tag) != "eintragungstext":
                continue
            text = _text(node, "text")
            if not text:
                continue
            column = _text(node, "spalte")
            entries.append(
                {
                    "column": column,
                    "column_label": COLUMN_LABELS.get(column, "Eintragung"),
                    "text": text,
                    "type_code": _text(node, "eintragungsart", "code"),
                }
            )

    statute_date = _text(auszug, "ersteSatzung", "satzungsdatum")
    statute_changed_date = _text(auszug, "letzteAenderung", "aenderungsdatum")
    last_entry_date = _text(auszug, "letzteEintragung")
    entry_count_raw = _text(auszug, "anzahlEintragungen")
    try:
        entry_count = int(entry_count_raw) if entry_count_raw else None
    except ValueError:
        entry_count = None
    retrieved_at = _text(auszug, "abrufdatum")
    retrieved_time = _text(auszug, "abrufuhrzeit")

    haystack = " ".join(
        [representation_rule, special_rule] + [e["text"] for e in entries]
    ).lower()
    dissolved = any(token in haystack for token in ("aufgelöst", "liquidator", "liquidation"))

    return {
        "source": "SI",
        "name": name,
        "seat": seat,
        "legal_form": legal_form,
        "legal_form_code": legal_form_code,
        "representation_rule": representation_rule,
        "special_representation_rule": special_rule,
        "officers": officers,
        "statute_date": statute_date,
        "statute_changed_date": statute_changed_date,
        "last_entry_date": last_entry_date,
        "entry_count": entry_count,
        "entries": entries,
        "dissolved": dissolved,
        "retrieved_at": retrieved_at,
        "retrieved_time": retrieved_time,
    }
