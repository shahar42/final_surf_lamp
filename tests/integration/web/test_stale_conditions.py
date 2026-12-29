"""
A beach with no lamps is not updated, so its readings can be months old when
someone registers there. No lamp may display them as if they were current.
"""

from datetime import datetime, timedelta, timezone

import pytest

from ..conftest import ALL_DAY, BROWSER_UA, LAMP_UA
from shared_config import LAMP_ONLINE_THRESHOLD_SECONDS

ENDPOINTS = ["/api/arduino/14/data", "/api/arduino/v2/14/data", "/api/arduino/v3/14/data"]


def age(seconds):
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=seconds)


@pytest.fixture
def lamp_at_age(make_location, make_user, make_arduino):
    def build(seconds, **user_fields):
        loc = make_location(last_updated=age(seconds))
        user = make_user(location=loc.location, **user_fields)
        make_arduino(14, user, loc.location)
        return loc
    return build


@pytest.mark.integration
@pytest.mark.parametrize("url", ENDPOINTS)
class TestLampPoll:
    def test_old_readings_are_refused(self, client, lamp_at_age, url):
        lamp_at_age(LAMP_ONLINE_THRESHOLD_SECONDS + 60)
        assert client.get(url, headers=LAMP_UA).status_code == 503

    def test_recent_readings_are_served(self, client, lamp_at_age, url):
        lamp_at_age(LAMP_ONLINE_THRESHOLD_SECONDS - 60)
        assert client.get(url, headers=LAMP_UA).status_code == 200

    def test_off_hours_still_reach_the_lamp(self, client, lamp_at_age, url):
        lamp_at_age(LAMP_ONLINE_THRESHOLD_SECONDS + 60, **ALL_DAY)
        assert client.get(url, headers=LAMP_UA).status_code == 200

    def test_never_updated_beach_is_refused(self, client, make_location, make_user, make_arduino, url):
        loc = make_location(wave_height_m=None, wave_period_s=None, wind_speed_mps=None, wind_direction_deg=None)
        make_arduino(14, make_user(location=loc.location), loc.location)
        assert client.get(url, headers=LAMP_UA).status_code == 503


@pytest.mark.integration
def test_dashboard_view_gets_a_normal_reply_marked_unavailable(client, lamp_at_age):
    lamp_at_age(LAMP_ONLINE_THRESHOLD_SECONDS + 60)
    resp = client.get(ENDPOINTS[0], headers=BROWSER_UA)
    assert resp.status_code == 200
    assert resp.get_json()["data_available"] is False
