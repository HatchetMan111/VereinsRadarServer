from __future__ import annotations

import re
from pathlib import Path

import pytest

from vereinsradar import portal

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8", errors="replace")


def test_parse_vr_results_real_fixture():
    # Echte Mannheim-Seite: mehr als 100 Treffer -> Portal kappt auf 100 und meldet das.
    parsed = portal.parse_results(fixture("search_results_vr.html"))
    assert parsed["total_count"] == 100
    assert parsed["total_is_exact"] is False
    assert parsed["truncated"] is True
    assert len(parsed["results"]) == 100
    first = parsed["results"][0]
    assert first["name"] == "1. Reitclub Keltern e.V."
    assert first["court"] == "Amtsgericht Mannheim"
    assert first["register_number"] == "VR 500678"
    assert first["register_type"] == "VR"
    assert first["seat"] == "Keltern"
    assert first["status"] == "aktuell"
    assert first["state"] == "Baden-Württemberg"
    assert "AD" in first["documents"]


def test_parse_without_truncation_flag():
    html = re.sub(r"Die maximale Trefferanzahl von 100 wurde überschritten\..*?weiter ein\.", "", fixture("search_results_vr.html"), flags=re.S)
    parsed = portal.parse_results(html)
    assert parsed["truncated"] is False
    assert parsed["total_is_exact"] is True
    assert len(parsed["results"]) == 100


def test_parse_truncated_flag_detected():
    html = fixture("search_results_vr.html")
    assert "maximale Trefferanzahl" in html
    parsed = portal.parse_results(html)
    assert parsed["truncated"] is True
    assert parsed["total_is_exact"] is False


def test_parse_internal_server_error_raises_clear_message():
    html = (
        "<html><head><title>Registerportal | Sitzungshinweis</title></head>"
        "<body><p>Interner Serverfehler (500) In der Anwendung ist ein Fehler aufgetreten.</p></body></html>"
    )
    with pytest.raises(portal.PortalUnavailableError) as exc:
        portal.parse_results(html)
    assert "HTTP 500" in str(exc.value)


def test_parse_empty_result():
    html = (
        "<html><head><title>Registerportal | Suchergebnis</title></head>"
        "<body><p>Es wurden keine Treffer gefunden.</p></body></html>"
    )
    parsed = portal.parse_results(html)
    assert parsed["results"] == []
    assert parsed["total_count"] == 0
    assert parsed["truncated"] is False


def test_build_search_form_data_vr_and_city_only():
    html = fixture("search_form.html")
    data = portal.build_search_form_data(html, {"q": "", "mode": "all", "register_type": "VR", "court": "B1601", "city": "Tauberbischofsheim"})
    assert data["form:schlagwoerter"] == ""
    assert data["form:registerArt_input"] == "VR"
    assert data["form:registergericht_input"] == "B1601"
    assert data["form:ort"] == "Tauberbischofsheim"
    assert data["form:ergebnisseProSeite_input"] == "100"
    assert data["form:btnSuche"] == ""
    assert "form:plz" not in data


def test_build_search_form_data_flags():
    html = fixture("search_form.html")
    data = portal.build_search_form_data(
        html,
        {
            "q": "Schützenverein",
            "mode": "exact",
            "similar": True,
            "include_deleted": True,
            "state": "Baden-Württemberg",
            "register_number": "VR 560010",
        },
    )
    assert data["form:schlagwoerter"] == "Schützenverein"
    assert data["form:schlagwortOptionen"] == "3"
    assert data["form:aenlichLautendeSchlagwoerterBoolChkbox_input"] == "on"
    assert data["form:auchGeloeschte_input"] == "on"
    assert data["form:Baden-Württemberg_input"] == "on"
    assert data["form:registerNummer"] == "VR 560010"
    assert "form:Bayern_input" not in data
    assert "form:registerArt_input" in data and data["form:registerArt_input"] == "VR"


def test_split_register_text():
    assert portal.split_register_text("Amtsgericht Mannheim VR 560010") == (
        "Amtsgericht Mannheim",
        "VR 560010",
        "VR",
    )
    assert portal.split_register_text("Amtsgericht Wuppertal VR 20419 früher Amtsgericht Remscheid") == (
        "Amtsgericht Wuppertal",
        "VR 20419",
        "VR",
    )
    with pytest.raises(portal.PortalFormatError):
        portal.split_register_text("Irgendwas ohne Nummer")


def test_courts_present():
    codes = {c["value"] for c in portal.COURTS}
    for code in ("B1204", "B1601", "B2609", "B2805"):
        assert code in codes
    assert portal.REGISTER_TYPES == ["VR"]
