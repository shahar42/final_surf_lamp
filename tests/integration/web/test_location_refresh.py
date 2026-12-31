"""A beach is fetched as soon as a lamp is placed there, if its data is old."""

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from .test_auth_flow import registration_form
from utils import location_refresh


@pytest.fixture
def updated(monkeypatch):
    names = []
    monkeypatch.setattr(location_refresh, "update_location", lambda engine, name: names.append(name))
    return names


@pytest.mark.integration
class TestTriggers:
    def test_registration(self, client, refreshed):
        client.post("/register", data=registration_form(location="Sdot Yam"))
        assert refreshed == ["Sdot Yam"]

    def test_failed_registration_does_not_fetch(self, client, lamp, refreshed):
        client.post("/register", data=registration_form(arduino_id=77, email=lamp[1].email))
        assert refreshed == []

    def test_linking_another_lamp(self, client, lamp, login, refreshed):
        login(lamp[1])
        client.post("/add-arduino", json={"mac_address": "A4:CF:12:34:56:78", "location": "Sdot Yam"})
        assert refreshed == ["Sdot Yam"]

    def test_changing_beach(self, client, lamp, login, refreshed):
        login(lamp[1])
        client.post("/update-location", json={"location": "Hilton Beach (Tel Aviv)"})
        assert refreshed == ["Hilton Beach (Tel Aviv)"]

    def test_beach_change_waits_for_the_new_data(self, client, lamp, login, monkeypatch):
        """The dashboard reloads on the reply, so the fetch must be done by then."""
        from blueprints import api_user
        done = []

        def slow_refresh(name):
            time.sleep(0.2)
            done.append(name)
        monkeypatch.setattr(location_refresh, "refresh_if_stale", slow_refresh)
        monkeypatch.setattr(api_user, "refresh_in_background", location_refresh.refresh_in_background)
        login(lamp[1])
        client.post("/update-location", json={"location": "Hilton Beach (Tel Aviv)"})
        assert done == ["Hilton Beach (Tel Aviv)"]

    def test_beach_change_does_not_wait_forever(self, client, lamp, login, monkeypatch):
        from blueprints import api_user
        release = threading.Event()
        monkeypatch.setattr(location_refresh, "refresh_if_stale", lambda name: release.wait(10))
        monkeypatch.setattr(api_user, "refresh_in_background", location_refresh.refresh_in_background)
        monkeypatch.setattr(api_user, "REFRESH_WAIT_SECONDS", 0.1)
        login(lamp[1])
        started = time.monotonic()
        resp = client.post("/update-location", json={"location": "Hilton Beach (Tel Aviv)"})
        release.set()
        assert resp.status_code == 200
        assert time.monotonic() - started < 5


@pytest.mark.integration
class TestRefresh:
    def test_old_beach_is_updated(self, make_location, updated):
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
        name = make_location(last_updated=old).location
        location_refresh.refresh_if_stale(name)
        assert updated == [name]

    def test_fresh_beach_is_left_alone(self, make_location, updated):
        location_refresh.refresh_if_stale(make_location().location)
        assert updated == []

    def test_failure_is_contained(self, monkeypatch):
        def boom(engine, name):
            raise RuntimeError("weather API down")
        monkeypatch.setattr(location_refresh, "update_location", boom)
        location_refresh.refresh_if_stale("Sdot Yam")

    def test_old_beach_is_not_cached(self, make_location, db_session):
        """Otherwise the dashboard would hide the new data for five minutes."""
        from utils import location_cache
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
        name = make_location(last_updated=old).location
        location_cache.get_location_from_db_cached(db_session, name)
        assert name not in location_cache._db_location_cache


@pytest.mark.integration
def test_web_logs_mask_api_keys(monkeypatch):
    handler = logging.StreamHandler()
    monkeypatch.setattr(logging.getLogger(), "handlers", [handler])
    location_refresh.mask_api_keys_in_logs()
    record = logging.LogRecord("x", logging.INFO, "", 0, "https://api/?lat=1&appid=SECRET", None, None)
    assert "SECRET" not in handler.format(record)
