"""
Measured wind from the Israel Meteorological Service (IMS) public file.

One file holds the last hour of readings from every station, so it is
downloaded once and shared by all beaches. IMS terms of use require crediting
IMS (see the dashboard) and monitoring the feed (failures are logged as errors).
"""

import logging
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

logger = logging.getLogger(__name__)

IMS_URL = "https://ims.gov.il/sites/default/files/ims_data/xml_files/imslasthour.xml"
IMS_TZ = timezone(timedelta(hours=2))  # IMS reports in Israel standard (winter) time all year

# IMS publishes a reading every 10 minutes, about 30 minutes after measuring it.
# In the December 2026 comparison a reading older than this was no more accurate
# than the average of the forecast sources.
MAX_READING_AGE = timedelta(minutes=100)
MAX_CLOCK_SKEW = timedelta(minutes=5)

# Shorter than the processor's cycle, so every cycle downloads once. A failure
# is remembered too: otherwise each beach would wait for the same timeout.
CACHE_SECONDS = 600
REQUEST_TIMEOUT_SECONDS = 15

_cache = {"expires": 0.0, "readings": {}}


def _parse(xml_bytes):
    """{station number: [(time, speed m/s, direction deg), ...]}, wind readings only."""
    readings = {}
    for obs in ET.fromstring(xml_bytes).iter("Observation"):
        try:
            reading = (
                datetime.fromisoformat(obs.findtext("time_obs")).replace(tzinfo=IMS_TZ),
                float(obs.findtext("WS")),
                float(obs.findtext("WD")),
            )
        except (TypeError, ValueError):
            continue  # this station did not report wind
        readings.setdefault(obs.findtext("stn_num"), []).append(reading)
    return readings


def _get_readings():
    if time.monotonic() < _cache["expires"]:
        return _cache["readings"]
    readings = {}
    try:
        response = requests.get(
            IMS_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=REQUEST_TIMEOUT_SECONDS
        )
        response.raise_for_status()
        readings = _parse(response.content)
        if not readings:
            logger.error("❌ IMS file contains no wind readings")
    except Exception as e:
        logger.error(f"❌ IMS wind file unavailable: {e}")
    _cache.update(expires=time.monotonic() + CACHE_SECONDS, readings=readings)
    return readings


def get_measured_wind(station):
    """Latest wind measured at a station, or None if there is no recent reading."""
    now = datetime.now(timezone.utc)
    recent = [
        r for r in _get_readings().get(station, [])
        if -MAX_CLOCK_SKEW <= now - r[0] <= MAX_READING_AGE
    ]
    if not recent:
        logger.error(f"❌ No recent IMS wind reading from station {station}")
        return None
    measured_at, speed, direction = max(recent)
    logger.info(f"✅ IMS station {station}: {speed} m/s measured at {measured_at.isoformat()}")
    return {"wind_speed_mps": speed, "wind_direction_deg": direction}
