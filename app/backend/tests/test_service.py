from __future__ import annotations

import json

import pytest

from vereinsradar import db, portal, service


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
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def search(self, params):
        self.calls.append(dict(params))
        if not self.responses:
            raise AssertionError("FakeClient: keine Antwort mehr")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def response(results, total=None, truncated=False):
    return {
        "results": results,
        "total_count": total if total is not None else len(results),
        "total_is_exact": not truncated,
        "truncated": truncated,
    }


def payload(**kw):
    base = {"q": "Sport", "mode": "all", "page_size": 100}
    base.update(kw)
    return base


def test_normalize_params_validation():
    p = service.normalize_params({"q": "  Sport   Verein  "})
    assert p["q"] == "Sport Verein"
    assert p["mode"] == "all"
    assert p["register_type"] == "VR"
    assert p["page_size"] == 100

    with pytest.raises(service.SearchValidationError):
        service.normalize_params({"q": "   "})
    with pytest.raises(service.SearchValidationError):
        service.normalize_params({"q": "", "city": "  "})
    with pytest.raises(service.SearchValidationError):
        service.normalize_params({"q": "x", "mode": "bogus"})
    with pytest.raises(service.SearchValidationError):
        service.normalize_params({"q": "x", "state": "Atlantis"})
    with pytest.raises(service.SearchValidationError):
        service.normalize_params({"q": "x", "court": "ZZZ"})
    with pytest.raises(service.SearchValidationError):
        service.normalize_params({"q": "x" * 201})


def test_normalize_params_allows_city_or_court_only():
    p = service.normalize_params({"city": "Tauberbischofsheim", "state": "Baden-Württemberg"})
    assert p["q"] == ""
    assert p["city"] == "Tauberbischofsheim"
    p = service.normalize_params({"court": "B1601"})
    assert p["q"] == "" and p["court"] == "B1601"
    p = service.normalize_params({"register_number": "560010"})
    assert p["register_number"] == "VR 560010"
    p = service.normalize_params({"q": "x", "page_size": 33})
    assert p["page_size"] == 100


def test_search_caching_and_quota(isolated_db):
    fake = FakeClient(response([make_result()], total=1))
    p = payload(q="Sport")
    res = service.perform_search(p, client=fake)
    assert res["cached"] is False
    assert res["total_count"] == 1
    assert len(res["results"]) == 1
    assert res["results"][0]["watched"] is False
    assert res["results"][0]["name"] == "Tauber Sportgemeinschaft e.V."
    assert res["quota"]["used"] == 1
    assert res["quota"]["remaining"] == res["quota"]["limit"] - 1

    res2 = service.perform_search(p, client=fake)
    assert res2["cached"] is True
    assert len(fake.calls) == 1
    assert res2["quota"]["used"] == 1
    assert service.search_history()[0]["cached"] is True


def test_search_truncated_flag_roundtrip(isolated_db):
    fake = FakeClient(response([make_result()], total=100, truncated=True))
    res = service.perform_search(payload(city="Tauberbischofsheim", q=""), client=fake)
    assert res["truncated"] is True
    assert res["total_is_exact"] is False
    res2 = service.perform_search(payload(city="Tauberbischofsheim", q=""), client=fake)
    assert res2["cached"] is True
    assert res2["truncated"] is True


def test_quota_exceeded(isolated_db):
    with db.db() as conn:
        db.set_setting(conn, "quota_per_hour", 1)
    fake = FakeClient(response([make_result()]), response([make_result(name="Zweiter Verein e.V.", register_number="VR 99")]))
    service.perform_search(payload(q="Erster"), client=fake)
    with pytest.raises(service.QuotaExceeded) as exc:
        service.perform_search(payload(q="Zweiter"), client=fake)
    assert exc.value.quota["remaining"] == 0


def test_watchlist_and_change_detection(isolated_db):
    fake = FakeClient(
        response([make_result()]),  # initiale Suche
        response([make_result(seat="Lauda-Königshofen")]),  # Watchlist-Prüfung: Sitz geändert
    )
    res = service.perform_search(payload(q="Sport"), client=fake)
    vid = res["results"][0]["id"]
    watch = service.add_watchlist(vid)
    assert watch["verein_id"] == vid
    items = service.list_watchlist()
    assert items[0]["id"] == vid and items[0]["watched"] is True
    assert items[0]["changes_open"] == 0

    check = service.check_watchlist_verein(vid, client=fake)
    assert check["found"] is True
    assert len(check["changes"]) == 1
    assert check["changes"][0]["field"] == "seat"
    changes = service.list_changes()
    assert len(changes) == 1
    assert changes[0]["verein_name"] == "Tauber Sportgemeinschaft e.V."
    assert changes[0]["new_value"] == "Lauda-Königshofen"
    assert changes[0]["old_value"] == "Tauberbischofsheim"
    assert service.acknowledge_change(changes[0]["id"]) is True
    assert service.list_changes(unacknowledged_only=True) == []

    detail = service.get_verein(vid)
    assert detail["seat"] == "Lauda-Königshofen"
    assert detail["watched"] is True
    assert detail["snapshots"] == 2
    assert detail["changes"][0]["field"] == "seat"
    assert service.remove_watchlist(vid) is True


def test_notes_update(isolated_db):
    fake = FakeClient(response([make_result()]))
    res = service.perform_search(payload(q="Sport"), client=fake)
    vid = res["results"][0]["id"]
    updated = service.update_notes(vid, "Mitgliederversammlung im Mai", ["Sport", "Sport", " lokal "])
    assert updated["note"] == "Mitgliederversammlung im Mai"
    assert updated["tags"] == ["Sport", "lokal"]
    assert service.update_notes(99999, "x", []) is None


def test_stats_and_export(isolated_db):
    fake = FakeClient(response([make_result(), make_result(name="Musikverein e.V.", register_number="VR 560011", court="Amtsgericht Stuttgart", state="Baden-Württemberg", seat="Stuttgart")]))
    service.perform_search(payload(q="Verein"), client=fake)
    ov = service.stats_overview(30)
    assert ov["vereine_total"] == 2
    assert ov["searches_total"] == 1
    assert ov["searches_live"] == 1
    assert ov["demo_seeded"] is False
    assert ov["recent_searches"]
    breakdown = service.stats_breakdown("court")
    assert {i["label"] for i in breakdown["items"]} == {"Amtsgericht Mannheim", "Amtsgericht Stuttgart"}
    dash = service.stats_dashboard(7)
    assert dash["overview"]["vereine_total"] == 2
    assert len(dash["timeseries"]["series"]) == 7
    assert "state" in dash["breakdowns"]
    with pytest.raises(service.SearchValidationError):
        service.stats_breakdown("bogus")

    response_ = service.perform_search(payload(q="Verein neu", city="Ulm"), client=FakeClient(response([make_result()])))
    assert response_["results"]

    filename, media, items = service.export_data("vereine", "csv")
    assert filename == "vereinsradar-vereine.csv"
    assert media.startswith("text/csv")
    csv_text = service.items_to_csv(items)
    assert "Tauber Sportgemeinschaft e.V." in csv_text
    name, media, items = service.export_data("watchlist", "json")
    assert name == "vereinsradar-watchlist.json"
    with pytest.raises(service.SearchValidationError):
        service.export_data("quatsch")


def test_settings_validation(isolated_db):
    s = service.get_settings()
    assert s["quota_per_hour"] == 20
    assert s["max_quota_per_hour"] == 60
    with pytest.raises(service.SearchValidationError):
        service.update_settings({"quota_per_hour": 61})
    with pytest.raises(service.SearchValidationError):
        service.update_settings({"quota_per_hour": 0})
    with pytest.raises(service.SearchValidationError):
        service.update_settings({"cache_ttl_hours": 0})
    with pytest.raises(service.SearchValidationError):
        service.update_settings({"watch_interval_hours": 169})
    s = service.update_settings({"quota_per_hour": 10, "cache_ttl_hours": 12, "watch_interval_hours": 48})
    assert s["quota_per_hour"] == 10
    assert s["cache_ttl_hours"] == 12
    assert s["watch_interval_hours"] == 48


def test_demo_seed_and_clear(isolated_db):
    seeded = service.seed_demo()
    assert seeded["seeded"] is True
    assert seeded["vereine"] == 30
    assert service.stats_overview(30)["vereine_total"] == 30
    assert service.get_settings()["demo_seeded"] is True
    items = service.list_watchlist()
    assert len(items) == 3
    assert any(i["changes_open"] > 0 for i in items)
    changes = service.list_changes()
    assert len(changes) == 2
    status = service.system_status()
    assert status["counts"]["vereine"] == 30
    service.clear_demo()
    assert service.stats_overview(30)["vereine_total"] == 0
    assert service.get_settings()["demo_seeded"] is False
    assert service.list_watchlist() == []
    assert service.list_changes() == []


def test_watchlist_unknown_raises(isolated_db):
    with pytest.raises(LookupError):
        service.add_watchlist(12345)


def test_identity_and_fields():
    fields = service._fields_from_result(make_result())
    assert fields["register_type"] == "VR"
    assert service.identity_key("Amtsgericht Mannheim", "VR 560010") == "amtsgericht mannheim|vr 560010"
    assert service._diff_fields(fields, {**fields, "status": "gelöscht"}) == [("status", "aktuell", "gelöscht")]


def test_unchanged_recheck_has_no_changes(isolated_db):
    fake = FakeClient(response([make_result()]), response([make_result()]))
    res = service.perform_search(payload(q="Sport"), client=fake)
    vid = res["results"][0]["id"]
    service.add_watchlist(vid)
    check = service.check_watchlist_verein(vid, client=fake)
    assert check["found"] is True
    assert check["changes"] == []
    assert service.list_changes() == []


def test_process_watchlist_due_handles_quota(isolated_db):
    fake = FakeClient(response([make_result()]))
    res = service.perform_search(payload(q="Sport"), client=fake)
    vid = res["results"][0]["id"]
    service.add_watchlist(vid)
    with db.db() as conn:
        conn.execute("UPDATE watchlist SET next_check_at = '2000-01-01T00:00:00Z' WHERE verein_id = ?", (vid,))
        db.set_setting(conn, "quota_per_hour", 1)
    processed = service.process_watchlist_due(client=FakeClient(), max_items=2)
    assert processed and processed[0]["ok"] is False and processed[0]["error"] == "quota"


def test_normalize_court_and_regno_direct_search(isolated_db):
    fake = FakeClient(response([make_result()]))
    res = service.perform_search({"court": "B1601", "city": "Tauberbischofsheim", "page_size": 100}, client=fake)
    assert res["results"]
    sent = fake.calls[0]
    assert sent["q"] == ""
    assert sent["court"] == "B1601"
    assert sent["city"] == "Tauberbischofsheim"
    assert sent["register_type"] == "VR"
