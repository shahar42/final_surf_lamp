"""
Integration tests for background_processor.process_all_lamps against SQLite.

Covers the per-cycle contract: one wave and one wind fetch per active
location, each with that location's own coordinates, staleness counting, and how failures of one location or one source affect the rest.
"""

from datetime import datetime

import pytest

import background_processor
import location_updater
import wind_sources

from .conftest import WAVE, WIND, location_row


@pytest.mark.integration
class TestFetchPlan:
    def test_one_wave_fetch_per_active_location(self, seed, fetch):
        seed(["Sdot Yam", "Hilton Beach (Tel Aviv)", "Bat Galim (Haifa)"])
        assert background_processor.process_all_lamps() is True
        assert len(fetch.wave_calls) == 3

    def test_each_location_gets_its_own_wind(self, seed, session, monkeypatch):
        from shared_config import get_api_sources_for_location
        speeds = {"Sdot Yam": 3.0, "Hilton Beach (Tel Aviv)": 1.0, "Bat Galim (Haifa)": 5.0}
        by_url = {get_api_sources_for_location(n)["wind"][0]: v for n, v in speeds.items()}

        def fake_wind(api_key, url, has_fallback=False):
            return {"wind_speed_mps": by_url[url], "wind_direction_deg": 90} if url in by_url else None

        monkeypatch.setattr(location_updater, "fetch_surf_data_with_fallback", lambda *a: dict(WAVE))
        monkeypatch.setattr(wind_sources, "fetch_surf_data", fake_wind)
        seed(list(speeds))
        assert background_processor.process_all_lamps() is True
        assert {n: location_row(session, n).wind_speed_mps for n in speeds} == speeds

    def test_location_without_arduinos_not_fetched(self, seed, fetch, session):
        import data_base
        seed(["Sdot Yam"])
        session.add(data_base.Location(location="Hilton Beach (Tel Aviv)", wave_api_url="w", wind_api_url="x"))
        session.commit()
        background_processor.process_all_lamps()
        assert len(fetch.wave_calls) == 1

    def test_no_active_locations_returns_false(self, fetch):
        assert background_processor.process_all_lamps() is False
        assert fetch.calls == []


@pytest.mark.integration
class TestDataWrittenToLocations:
    def test_readings_written_to_location_row(self, seed, fetch, session):
        seed(["Sdot Yam"])
        background_processor.process_all_lamps()
        row = location_row(session, "Sdot Yam")
        assert row.wave_height_m == WAVE["wave_height_m"]
        assert row.wave_period_s == WAVE["wave_period_s"]
        assert row.wind_speed_mps == WIND["wind_speed_mps"]
        assert row.wind_direction_deg == WIND["wind_direction_deg"]

    def test_changed_data_resets_counter_and_updates_last_value_change(self, seed, fetch, session):
        old = datetime(2026, 1, 1)
        seed(["Sdot Yam"], last_value_change=old)
        row = location_row(session, "Sdot Yam")
        row.consecutive_identical_updates = 4
        session.commit()

        background_processor.process_all_lamps()

        row = location_row(session, "Sdot Yam")
        assert row.consecutive_identical_updates == 0
        assert row.last_value_change > old

    def test_identical_data_increments_counter_keeps_last_value_change(self, seed, fetch, session):
        old = datetime(2026, 1, 1)
        seed(["Sdot Yam"], old_values={**WAVE, **WIND}, last_value_change=old)

        background_processor.process_all_lamps()
        background_processor.process_all_lamps()

        row = location_row(session, "Sdot Yam")
        assert row.consecutive_identical_updates == 2
        assert row.last_value_change == old

    def test_upsert_creates_missing_location_row_with_urls(self, seed, fetch, session):
        """An arduino can point at a beach with no locations row yet (fresh
        registration race); the processor must create it from beaches.py."""
        seed(["Sdot Yam"], with_rows=False)
        assert background_processor.process_all_lamps() is True
        row = location_row(session, "Sdot Yam")
        assert "marine-api.open-meteo.com" in row.wave_api_url
        assert "api.open-meteo.com" in row.wind_api_url
        assert row.wave_height_m == WAVE["wave_height_m"]


@pytest.mark.integration
class TestFailures:
    def test_wave_fetch_failure_skips_location_not_cycle(self, seed, fetch, session):
        seed(["Sdot Yam", "Hilton Beach (Tel Aviv)"])
        # Hilton's marine URL carries its own coordinates; fail only that one.
        from shared_config import get_api_sources_for_location
        hilton_wave = get_api_sources_for_location("Hilton Beach (Tel Aviv)")["wave"][0]
        fetch.fail.add(hilton_wave.split("?")[1])

        assert background_processor.process_all_lamps() is True

        assert location_row(session, "Sdot Yam").wave_height_m == WAVE["wave_height_m"]
        assert location_row(session, "Hilton Beach (Tel Aviv)").wave_height_m == 0.5  # untouched

    def test_wind_failure_still_updates_wave(self, seed, fetch, session):
        seed(["Sdot Yam"])
        fetch.fail.update({"wind_speed_10m", "openweathermap"})
        assert background_processor.process_all_lamps() is True
        assert location_row(session, "Sdot Yam").wave_height_m == WAVE["wave_height_m"]

    def test_wind_failure_keeps_last_reading(self, seed, fetch, session):
        seed(["Sdot Yam"])  # seeded with 2.0 m/s from 90
        fetch.fail.update({"wind_speed_10m", "openweathermap"})
        background_processor.process_all_lamps()
        row = location_row(session, "Sdot Yam")
        assert row.wind_speed_mps == 2.0
        assert row.wind_direction_deg == 90

    def test_wind_failure_at_new_beach_saves_unknown_not_calm(self, seed, fetch, session):
        seed(["Sdot Yam"], with_rows=False)
        fetch.fail.update({"wind_speed_10m", "openweathermap"})
        background_processor.process_all_lamps()
        assert location_row(session, "Sdot Yam").wind_speed_mps is None

    def test_cycle_returns_false_on_db_error(self, seed, fetch, monkeypatch):
        from sqlalchemy import create_engine
        seed(["Sdot Yam"])
        broken = create_engine("sqlite:////nonexistent-dir/never.db")
        monkeypatch.setattr(background_processor, "engine", broken)
        assert background_processor.process_all_lamps() is False
        assert fetch.calls == []


@pytest.mark.integration
class TestMeasuredWind:
    def test_nearby_station_wins_and_forecasts_are_not_asked(self, seed, fetch, session, ims_wind):
        ims_wind["46"] = {"wind_speed_mps": 9.0, "wind_direction_deg": 300}
        seed(["Sdot Yam"])
        background_processor.process_all_lamps()
        row = location_row(session, "Sdot Yam")
        assert (row.wind_speed_mps, row.wind_direction_deg) == (9.0, 300)
        assert fetch.wind_calls == []

    def test_beach_far_from_any_station_uses_forecasts(self, seed, fetch, session, ims_wind):
        ims_wind.update({n: {"wind_speed_mps": 9.0, "wind_direction_deg": 300} for n in ("106", "44", "46", "178")})
        seed(["Ashdod (Gil Beach)"])
        background_processor.process_all_lamps()
        assert location_row(session, "Ashdod (Gil Beach)").wind_speed_mps == WIND["wind_speed_mps"]


@pytest.mark.integration
class TestWindFallbackEndToEnd:
    def test_wind_falls_back_to_openweathermap_when_open_meteo_fails(self, seed, session, monkeypatch):
        """Real weather client + mocked HTTP: Open-Meteo wind 503,
        OpenWeatherMap answers, lamps get OWM wind."""
        import json
        import responses
        import weather_api_client
        from tests.unit.processor.conftest import _load

        seed(["Sdot Yam"])
        monkeypatch.setattr(weather_api_client.time, "sleep", lambda s: None)

        from shared_config import get_api_sources_for_location
        real = get_api_sources_for_location("Sdot Yam")
        owm_url = "https://api.openweathermap.org/data/2.5/weather?lat=32.4425&lon=34.8683&appid=test"
        monkeypatch.setattr(location_updater, "get_api_sources_for_location",
                            lambda name: {"wave": real["wave"], "wind": [real["wind"][0], owm_url]})

        marine = _load("open_meteo_marine.json")
        owm = _load("openweathermap_weather.json")

        with responses.RequestsMock() as rsps:
            rsps.add(responses.GET, real["wave"][0], json=marine)
            rsps.add(responses.GET, real["wind"][0], status=503)
            rsps.add(responses.GET, owm_url, json=owm)
            assert background_processor.process_all_lamps() is True

        row = location_row(session, "Sdot Yam")
        assert row.wind_speed_mps == owm["wind"]["speed"]
        assert row.wind_direction_deg == owm["wind"]["deg"]
        assert row.wave_height_m > 0
