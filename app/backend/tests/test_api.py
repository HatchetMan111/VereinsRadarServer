from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vereinsradar import portal, zufi
from vereinsradar.main import app


def make_result(**overrides):
    base = {
        "name": "Tauber Sportgemeinschaft e.V.",
        "seat": "Tauberbischofsheim",
        "state": "Baden-Württemberg",
        "court": "Amtsgericht Mannheim",
        "register_number": "VR 560010",
        "register_type": "VR",
        "status": "aktuell",
        "documents": ["AD", "CD"],
        "history": [],
    }
    base.update(overrides)
    return base


class FakeClient:
    def __init__(self, results=None):
        self.results = results or [make_result()]
        self.calls = 0
        self.document_calls = 0

    def search(self, params):
        self.calls += 1
        return {"results": self.results, "total_count": len(self.results), "total_is_exact": True, "truncated": False}

    def fetch_document(self, params, court, register_number, doc_type="SI"):
        self.document_calls += 1
        fixture = Path(__file__).parent / "fixtures" / "vr_si_560070.xml"
        return {
            "doc_type": doc_type,
            "filename": "SI_560070.xml",
            "content_type": "application/xml",
            "content": fixture.read_bytes(),
        }


@pytest.fixture()
def client(isolated_db, monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(portal, "PortalClient", lambda *a, **k: fake)
    with TestClient(app) as test_client:
        test_client.fake = fake
        yield test_client


def test_health_and_auth_flow(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    r = client.get("/api/auth/status")
    assert r.json() == {"setup_required": True, "authenticated": False}
    assert client.get("/api/meta").status_code == 401
    assert client.get("/api/stats/overview").status_code == 401

    r = client.post("/api/auth/setup", json={"password": "short"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "weak_password"

    r = client.post("/api/auth/setup", json={"password": "geheim123"})
    assert r.status_code == 200
    assert client.get("/api/auth/status").json() == {"setup_required": False, "authenticated": True}
    assert client.get("/api/meta").status_code == 200
    assert client.post("/api/auth/setup", json={"password": "geheim123"}).status_code == 400

    r = client.post("/api/auth/logout")
    assert r.status_code == 200
    assert client.get("/api/meta").status_code == 401
    assert client.post("/api/auth/login", json={"password": "falsch"}).status_code == 401
    r = client.post("/api/auth/login", json={"password": "geheim123"})
    assert r.status_code == 200
    assert client.get("/api/meta").status_code == 200

    r = client.post("/api/auth/password", json={"current_password": "falsch", "new_password": "neuespasswort"})
    assert r.status_code == 400
    r = client.post("/api/auth/password", json={"current_password": "geheim123", "new_password": "neuespasswort"})
    assert r.status_code == 200
    assert client.get("/api/meta").status_code == 200
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"password": "geheim123"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "neuespasswort"}).status_code == 200


def auth(client):
    client.post("/api/auth/setup", json={"password": "geheim123"})


def test_meta_fields(client):
    auth(client)
    meta = client.get("/api/meta").json()
    assert meta["version"]
    assert meta["result_limit"] == 100
    assert meta["register_types"] if "register_types" in meta else True
    assert len(meta["states"]) == 16
    assert any(c["value"] == "B1601" for c in meta["courts"])
    assert meta["quota"]["limit"] >= 1
    assert meta["change_field_labels"]["name"] == "Vereinsname"


def test_search_validation_and_flow(client):
    auth(client)
    r = client.post("/api/search", json={"q": "", "city": "", "court": ""})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "validation"
    assert "Suchbegriff" in r.json()["detail"]["message"]

    r = client.post("/api/search", json={"q": "", "city": "Tauberbischofsheim", "state": "Baden-Württemberg"})
    assert r.status_code == 200
    body = r.json()
    assert body["total_count"] == 1
    assert body["cached"] is False
    assert body["truncated"] is False
    vid = body["results"][0]["id"]

    r2 = client.post("/api/search", json={"q": "", "city": "Tauberbischofsheim", "state": "Baden-Württemberg"})
    assert r2.json()["cached"] is True

    r = client.get(f"/api/vereine/{vid}")
    assert r.status_code == 200
    assert r.json()["name"] == "Tauber Sportgemeinschaft e.V."
    assert r.json()["watched"] is False
    assert client.get("/api/vereine/99999").status_code == 404

    r = client.patch(f"/api/vereine/{vid}/notes", json={"note": "Notiz", "tags": ["Sport"]})
    assert r.status_code == 200
    assert r.json()["note"] == "Notiz"
    assert r.json()["tags"] == ["Sport"]

    # Registerdetails (SI) laden, cachen und im Profil ausliefern
    assert client.get(f"/api/vereine/{vid}").json()["details"] is None
    r = client.post(f"/api/vereine/{vid}/details", json={})
    assert r.status_code == 200
    body = r.json()
    assert body["cached"] is False
    assert body["details"]["officers"][0]["name"] == "Reinhold Keller"
    assert body["details"]["entry_count"] == 4
    assert client.fake.document_calls == 1
    r = client.post(f"/api/vereine/{vid}/details", json={"refresh": False})
    assert r.status_code == 200 and r.json()["cached"] is True
    assert client.fake.document_calls == 1
    profile = client.get(f"/api/vereine/{vid}").json()
    assert profile["details"]["statute_date"] == "2021-11-20"
    assert profile["details_filename"] == "SI_560070.xml"
    assert client.post("/api/vereine/99999/details", json={}).status_code == 404

    r = client.post("/api/watchlist", json={"verein_id": vid})
    assert r.status_code == 200
    items = client.get("/api/watchlist").json()["items"]
    assert len(items) == 1 and items[0]["id"] == vid
    assert client.post("/api/watchlist", json={"verein_id": 99999}).status_code == 404

    client.fake.results = [make_result(seat="Lauda-Königshofen")]
    r = client.post(f"/api/watchlist/{vid}/check")
    assert r.status_code == 200
    assert len(r.json()["changes"]) == 1
    changes = client.get("/api/changes").json()["items"]
    assert len(changes) == 1
    assert changes[0]["verein_name"] == "Tauber Sportgemeinschaft e.V."

    assert client.post(f"/api/changes/{changes[0]['id']}/ack").status_code == 200
    assert client.get("/api/changes?open_only=true").json()["items"] == []

    assert client.delete(f"/api/watchlist/{vid}").status_code == 200
    assert client.get("/api/watchlist").json()["items"] == []

    hist = client.get("/api/history").json()["items"]
    assert hist
    assert any(h["cached"] for h in hist)


def test_stats_export_demo_settings(client):
    auth(client)
    client.post("/api/search", json={"q": "Sport"})
    dash = client.get("/api/stats/dashboard?days=30").json()
    assert dash["overview"]["vereine_total"] == 1
    assert "court" in dash["breakdowns"]
    assert client.get("/api/stats/overview?days=7").json()["changes_open"] == 0
    assert client.get("/api/stats/breakdown?dimension=state").status_code == 200
    assert client.get("/api/stats/breakdown?dimension=bogus").status_code == 400
    assert client.get("/api/stats/timeseries?days=7").json()["range_days"] == 7

    r = client.get("/api/export?kind=vereine&fmt=csv")
    assert r.status_code == 200
    assert "Tauber Sportgemeinschaft e.V." in r.text
    r = client.get("/api/export?kind=vereine&fmt=json")
    assert r.status_code == 200
    assert r.json()["count"] == 1
    assert client.get("/api/export?kind=bogus&fmt=csv").status_code == 400

    r = client.patch("/api/settings", json={"quota_per_hour": 61})
    assert r.status_code == 400
    r = client.patch("/api/settings", json={"quota_per_hour": 10})
    assert r.status_code == 200
    assert r.json()["quota_per_hour"] == 10

    r = client.post("/api/demo/seed")
    assert r.status_code == 200
    assert r.json()["vereine"] == 30
    assert client.get("/api/stats/overview").json()["vereine_total"] == 31
    r = client.post("/api/demo/clear")
    assert r.status_code == 200
    assert client.get("/api/stats/overview").json()["vereine_total"] == 1

    st = client.get("/api/system/status").json()
    assert st["version"]
    assert st["counts"]["vereine"] == 1


def test_zufi_endpoints(client, monkeypatch):
    auth(client)
    sample = {
        "supported": True,
        "plz": "97941",
        "places": [{"name": "Tauberbischofsheim"}],
        "court": {"name": "Amtsgericht Mannheim"},
        "courts": [{"name": "Amtsgericht Mannheim"}],
        "service": {"name": "Vereinsregister - Einsicht nehmen", "texts": {}, "formulare": []},
        "hint": "",
        "cached": False,
    }
    monkeypatch.setattr(zufi, "find_court", lambda plz, ags="": sample)
    r = client.get("/api/zufi/court?plz=97941")
    assert r.status_code == 200
    assert r.json()["court"]["name"] == "Amtsgericht Mannheim"

    def bad(*a, **k):
        raise zufi.ZufiError("kaputt")

    monkeypatch.setattr(zufi, "find_court", bad)
    r = client.get("/api/zufi/court?plz=97941")
    assert r.status_code == 502
    assert r.json()["detail"]["code"] == "zufi_error"

    monkeypatch.setattr(zufi, "search_services", lambda query, limit=8: [{"id": "78", "name": "Vereinsregister - Einsicht nehmen"}])
    r = client.get("/api/zufi/services?query=Vereinsregister")
    assert r.status_code == 200
    assert r.json()["items"][0]["id"] == "78"
