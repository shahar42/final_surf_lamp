"""Which wind a beach gets: a nearby IMS station, else the forecast average."""

import pytest
import responses
from freezegun import freeze_time

import ims_client
import wind_sources
from locations.ims_stations import get_ims_station_for_beach

NOW = "2026-12-31 06:23:00"  # 08:23 in Israel


def obs(station, time, speed, direction):
    return (f"<Observation><stn_num>{station}</stn_num><time_obs>{time}</time_obs>"
            f"<WD>{direction}</WD><WS>{speed}</WS></Observation>")


def ims_file(*observations):
    return "<RealTimeData>" + "".join(observations) + "</RealTimeData>"


@pytest.fixture(autouse=True)
def empty_cache():
    ims_client._cache.update(expires=0.0, readings={})
    yield
    ims_client._cache.update(expires=0.0, readings={})


@pytest.fixture
def ims():
    with responses.RequestsMock() as mock:
        yield mock


@freeze_time(NOW)
class TestMeasuredWind:
    def test_latest_reading_of_the_station(self, ims):
        ims.add(responses.GET, ims_client.IMS_URL, body=ims_file(
            obs(46, "2026-12-31T07:50:00", 3.9, 132), obs(46, "2026-12-31T07:40:00", 3.0, 120),
            obs(178, "2026-12-31T07:50:00", 8.0, 10)))
        assert ims_client.get_measured_wind("46") == {"wind_speed_mps": 3.9, "wind_direction_deg": 132}

    def test_blank_reading_is_skipped(self, ims):
        ims.add(responses.GET, ims_client.IMS_URL, body=ims_file(
            obs(46, "2026-12-31T07:40:00", 3.0, 120), obs(46, "2026-12-31T07:50:00", "", "")))
        assert ims_client.get_measured_wind("46")["wind_speed_mps"] == 3.0

    @pytest.mark.parametrize("time, usable", [
        ("2026-12-31T06:50:00", True),   # 93 minutes old
        ("2026-12-31T06:40:00", False),  # 103 minutes old
        ("2026-12-31T08:50:00", False),  # from the future: the clock assumption is wrong
    ])
    def test_only_recent_readings_count(self, ims, time, usable):
        ims.add(responses.GET, ims_client.IMS_URL, body=ims_file(obs(46, time, 3.0, 120)))
        assert (ims_client.get_measured_wind("46") is not None) is usable

    @pytest.mark.parametrize("reply", [{"status": 503}, {"body": "<html>not the file"}])
    def test_failure_gives_none_and_is_not_repeated_per_beach(self, ims, reply):
        ims.add(responses.GET, ims_client.IMS_URL, **reply)
        assert ims_client.get_measured_wind("46") is None
        assert ims_client.get_measured_wind("178") is None
        assert len(ims.calls) == 1

    def test_one_download_serves_all_beaches(self, ims):
        ims.add(responses.GET, ims_client.IMS_URL, body=ims_file(
            obs(46, "2026-12-31T07:50:00", 3.9, 132), obs(178, "2026-12-31T07:50:00", 8.0, 10)))
        ims_client.get_measured_wind("46")
        ims_client.get_measured_wind("178")
        assert len(ims.calls) == 1


@pytest.mark.parametrize("beach, station", [
    ("Olga Beach (Hadera)", "46"), ("Caesarea (Arches)", "46"), ("Sdot Yam", "46"),
    ("Hilton Beach (Tel Aviv)", "178"),
    ("Achziv Beach", "106"), ("Betzet Beach", "106"),
    ("Ashdod (Gil Beach)", None), ("Waikiki Beach (Honolulu)", None), ("No Such Beach", None),
])
def test_station_for_beach(beach, station):
    assert get_ims_station_for_beach(beach) == station


class TestForecastAverage:
    @pytest.fixture
    def forecasts(self, monkeypatch):
        answers = {}
        monkeypatch.setattr(wind_sources, "get_measured_wind", lambda station: None)
        monkeypatch.setattr(wind_sources, "fetch_surf_data", lambda key, url, has_fallback: answers.get(url))
        return answers

    def test_average_of_both(self, forecasts):
        forecasts["a"] = {"wind_speed_mps": 4.0, "wind_direction_deg": 350}
        forecasts["b"] = {"wind_speed_mps": 4.0, "wind_direction_deg": 10}
        assert wind_sources.get_wind("Sdot Yam", ["a", "b"]) == {"wind_speed_mps": 4.0, "wind_direction_deg": 0}

    def test_one_answer_is_used_as_is(self, forecasts):
        forecasts["b"] = {"wind_speed_mps": 6.5, "wind_direction_deg": 270}
        assert wind_sources.get_wind("Sdot Yam", ["a", "b"]) == {"wind_speed_mps": 6.5, "wind_direction_deg": 270}

    def test_no_answer(self, forecasts):
        assert wind_sources.get_wind("Sdot Yam", ["a", "b"]) is None

    def test_real_calm_is_not_sent_as_zero(self, monkeypatch):
        monkeypatch.setattr(wind_sources, "get_measured_wind",
                            lambda station: {"wind_speed_mps": 0.0, "wind_direction_deg": 74.0})
        assert wind_sources.get_wind("Sdot Yam", [])["wind_speed_mps"] == wind_sources.CALM_WIND_MPS
