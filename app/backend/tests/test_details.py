from __future__ import annotations

from pathlib import Path

import pytest

from vereinsradar import db, details, portal, service

FIXTURE_SI = Path(__file__).parent / "fixtures" / "vr_si_560070.xml"
FIXTURE_BYTES = FIXTURE_SI.read_bytes()


def make_result(**overrides):
    base = {
        "name": "Aero Club Tauberbischofsheim e. V.",
        "seat": "Tauberbischofsheim",
        "state": "Baden-Württemberg",
        "court": "Amtsgericht Mannheim",
        "register_number": "VR 560070",
        "register_type": "VR",
        "status": "aktuell",
        "documents": ["AD", "CD", "SI"],
        "history": [],
    }
    base.update(overrides)
    return base


class FakeSearchClient:
    def search(self, params):
        return {"results": [make_result()], "total_count": 1, "total_is_exact": True, "truncated": False}


class FakeDetailsClient:
    def __init__(self, content=FIXTURE_BYTES, error=None):
        self.content = content
        self.error = error
        self.calls: list[tuple] = []

    def fetch_document(self, params, court, register_number, doc_type="SI"):
        self.calls.append((params, court, register_number, doc_type))
        if self.error is not None:
            raise self.error
        return {
            "doc_type": doc_type,
            "filename": "SI_560070.xml",
            "content_type": "application/xml",
            "content": self.content,
        }


@pytest.fixture()
def verein_id(isolated_db):
    result = service.perform_search({"q": "Aero Club", "mode": "all"}, client=FakeSearchClient())
    return result["results"][0]["id"]


def test_parse_si_fixture():
    parsed = details.parse_si_xml(FIXTURE_BYTES)
    assert parsed["source"] == "SI"
    assert parsed["name"] == "Aero Club Tauberbischofsheim e. V."
    assert parsed["seat"] == "Tauberbischofsheim"
    assert parsed["legal_form"] == "eingetragener Verein (e.V.)"
    assert parsed["representation_rule"].startswith("Vertretungsberechtigt sind der 1. und der 2. Vorsitzende")
    assert [o["name"] for o in parsed["officers"]] == ["Reinhold Keller", "Martin Bauer"]
    assert parsed["officers"][0]["birth_date"] == "1951-05-29"
    assert parsed["officers"][0]["city"] == "Tauberbischofsheim"
    assert parsed["statute_date"] == "2021-11-20"
    assert parsed["statute_changed_date"] == "2025-04-05"
    assert parsed["last_entry_date"] == "2025-12-04"
    assert parsed["entry_count"] == 4
    assert parsed["dissolved"] is False
    assert parsed["retrieved_at"] == "2026-12-21"
    assert len(parsed["entries"]) == 7
    assert any("Satzung vom" in e["text"] for e in parsed["entries"])
    assert all(e["column_label"] for e in parsed["entries"])


def test_parse_si_invalid_and_dissolved():
    with pytest.raises(ValueError):
        details.parse_si_xml(b"<kaputt>")

    xml = """<?xml version="1.0"?>
    <nachricht xmlns="http://www.xjustiz.de">
      <fachdatenRegister>
        <basisdatenRegister>
          <rechtstraeger>
            <bezeichnung><bezeichnung.aktuell>Testverein e.V.</bezeichnung.aktuell></bezeichnung>
            <sitz><ort>Musterstadt</ort></sitz>
            <angabenZurRechtsform><rechtsform><code>211000</code></rechtsform></angabenZurRechtsform>
          </rechtstraeger>
        </basisdatenRegister>
        <auszug>
          <eintragungstext><spalte>5</spalte><text>Der Verein ist aufgelöst. Liquidator: Erika Mustermann.</text></eintragungstext>
          <ersteSatzung><satzungsdatum>2001-01-01</satzungsdatum></ersteSatzung>
          <anzahlEintragungen>abc</anzahlEintragungen>
        </auszug>
      </fachdatenRegister>
    </nachricht>""".encode("utf-8")
    parsed = details.parse_si_xml(xml)
    assert parsed["name"] == "Testverein e.V."
    assert parsed["seat"] == "Musterstadt"
    assert parsed["dissolved"] is True
    assert parsed["entry_count"] is None
    assert parsed["statute_date"] == "2001-01-01"
    assert parsed["officers"] == []


def test_fetch_details_cached_and_quota(verein_id):
    client = FakeDetailsClient()
    first = service.fetch_verein_details(verein_id, client=client)
    assert first["cached"] is False
    assert first["details"]["name"] == "Aero Club Tauberbischofsheim e. V."
    assert first["filename"] == "SI_560070.xml"
    assert len(first["details"]["officers"]) == 2
    assert len(client.calls) == 1
    params, court, reg, doc_type = client.calls[0]
    assert court == "Amtsgericht Mannheim" and reg == "VR 560070" and doc_type == "SI"
    assert params["court"] == "B1601"
    assert params["include_deleted"] is True
    # Suche (1) + Detail (2) = 3 Quota-Einheiten
    assert first["quota"]["used"] == 3

    second = service.fetch_verein_details(verein_id, client=FakeDetailsClient(error=AssertionError("darf nicht laden")))
    assert second["cached"] is True
    assert second["details"]["entry_count"] == 4

    refreshed = service.fetch_verein_details(verein_id, refresh=True, client=client)
    assert refreshed["cached"] is False
    assert len(client.calls) == 2
    assert refreshed["quota"]["used"] == 5

    detail = service.get_verein(verein_id)
    assert detail["details"]["statute_date"] == "2021-11-20"
    assert detail["details_fetched_at"]
    assert detail["details_filename"] == "SI_560070.xml"


def test_fetch_details_quota_limit(verein_id):
    # Bereits 1 Einheit durch die Suche verbraucht -> Limit 3 lässt genau einen Detailabruf zu
    service.update_settings({"quota_per_hour": 3})
    first = service.fetch_verein_details(verein_id, client=FakeDetailsClient())
    assert first["quota"]["remaining"] == 0
    with pytest.raises(service.QuotaExceeded):
        service.fetch_verein_details(verein_id, refresh=True, client=FakeDetailsClient())


def test_fetch_details_not_found_and_demo(isolated_db):
    with pytest.raises(LookupError):
        service.fetch_verein_details(99999)

    service.seed_demo()
    demo = service.list_vereine()[0]
    with pytest.raises(service.SearchValidationError):
        service.fetch_verein_details(demo["id"])


def test_fetch_details_portal_errors(verein_id):
    with pytest.raises(portal.PortalFormatError):
        service.fetch_verein_details(verein_id, client=FakeDetailsClient(error=portal.PortalFormatError("kein SI")))

    with pytest.raises(portal.PortalFormatError):
        service.fetch_verein_details(verein_id, client=FakeDetailsClient(content=b"<kaputt>"))

    with db.db() as conn:
        failed = conn.execute("SELECT COUNT(*) AS c FROM api_requests WHERE kind = 'portal_detail' AND status = 0").fetchone()["c"]
        stored = conn.execute("SELECT COUNT(*) AS c FROM verein_details WHERE verein_id = ?", (verein_id,)).fetchone()["c"]
    assert failed == 2
    assert stored == 0
