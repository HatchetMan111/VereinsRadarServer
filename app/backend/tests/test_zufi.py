from __future__ import annotations

import json
from pathlib import Path

import pytest

from vereinsradar import zufi

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_lookup_places_bw(monkeypatch):
    monkeypatch.setattr(zufi, "_http_get_json", lambda url, params, timeout: load("openplz_97941.json"))
    places = zufi.lookup_places("97941")
    assert len(places) == 1
    p = places[0]
    assert p["name"] == "Tauberbischofsheim"
    assert p["municipality_key"] == "08128115"
    assert p["state_name"] == "Baden-Württemberg"
    assert p["district_name"] == "Main-Tauber-Kreis"


def test_lookup_places_invalid_plz():
    with pytest.raises(zufi.ZufiError):
        zufi.lookup_places("123")


def test_parse_leistung_fixture():
    data = load("zufi_leistung78.json")
    service = zufi._parse_leistung(data)
    assert service["name"] == "Vereinsregister - Einsicht nehmen"
    assert service["texts"]["zustaendigkeit"].startswith("für die Führung des Vereinsregisters")
    assert "Amtsgericht Mannheim" in [c["name"] for c in service["organisationseinheiten"]]
    court = service["organisationseinheiten"][0]
    assert court["address"]["zip"] == "68159"
    assert court["phone"] == "0621/292-0"
    assert court["email"] == "Poststelle@AGMannheim.JUSTIZ.BWL.de"
    assert court["egvp"].startswith("DE.Justiz.")
    assert service["formulare"][0]["name"] == "Vereinsregister"
    assert "handelsregister.de" in service["formulare"][0]["url"]


def test_find_court_bw(monkeypatch, isolated_db):
    monkeypatch.setattr(
        zufi,
        "lookup_places",
        lambda plz: [
            {
                "postal_code": "97941",
                "name": "Tauberbischofsheim",
                "municipality_key": "08128115",
                "municipality_name": "Tauberbischofsheim, Stadt",
                "district_key": "08128",
                "district_name": "Main-Tauber-Kreis",
                "state_key": "08",
                "state_name": "Baden-Württemberg",
            }
        ],
    )
    called = {}

    def fake_fetch(plz, ags):
        called["plz"] = plz
        called["ags"] = ags
        return zufi._parse_leistung(load("zufi_leistung78.json"))

    monkeypatch.setattr(zufi, "fetch_leistung", fake_fetch)
    result = zufi.find_court("97941")
    assert result["supported"] is True
    assert called == {"plz": "97941", "ags": "08128115"}
    assert result["court"]["name"] == "Amtsgericht Mannheim"
    assert result["service"]["texts"]["kosten"]
    # zweiter Aufruf kommt aus dem Cache
    result2 = zufi.find_court("97941")
    assert result2["cached"] is True
    assert called == {"plz": "97941", "ags": "08128115"}


def test_find_court_outside_bw(monkeypatch):
    def fake_lookup(plz):
        return [
            {
                "postal_code": "80331",
                "name": "München",
                "municipality_key": "09162000",
                "municipality_name": "München, Landeshauptstadt",
                "district_key": "09162",
                "district_name": "München, Landeshauptstadt",
                "state_key": "09",
                "state_name": "Bayern",
            }
        ]

    monkeypatch.setattr(zufi, "lookup_places", fake_lookup)

    def boom(*a, **k):
        raise AssertionError("fetch_leistung darf außerhalb BW nicht aufgerufen werden")

    monkeypatch.setattr(zufi, "fetch_leistung", boom)
    result = zufi.find_court("80331", use_cache=False)
    assert result["supported"] is False
    assert result["reason"] == "ausserhalb_bw"
    assert "Baden-Württemberg" in result["hint"]
    assert result["places"][0]["municipality_name"] == "München, Landeshauptstadt"


def test_search_services_filters_leistungen(monkeypatch):
    payload = {
        "items": [
            {"id": "78", "typ": "LEISTUNG", "name": "Vereinsregister - Einsicht nehmen", "kurzbeschreibung": "x"},
            {"id": "O1", "typ": "ORGANISATIONSEINHEIT", "name": "Amtsgericht", "kurzbeschreibung": "y"},
            {"id": "1083", "typ": "LEISTUNG", "name": "Vereinsregister - Eintragung beantragen", "kurzbeschreibung": "z"},
        ]
    }
    monkeypatch.setattr(zufi, "_http_get_json", lambda url, params, timeout: payload)
    items = zufi.search_services("Vereinsregister")
    assert [i["id"] for i in items] == ["78", "1083"]
    assert items[0]["url"].endswith("/zufi/leistungen/78")
