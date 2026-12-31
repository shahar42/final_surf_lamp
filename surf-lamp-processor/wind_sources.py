"""
Decide the wind to show for a beach.

1. A nearby IMS station, when it has a recent measurement.
2. Otherwise the average of the forecast sources that answered.
"""

import logging
import math
import os
import sys

from ims_client import get_measured_wind
from surf_data_transformer import normalize_low_values
from weather_api_client import fetch_surf_data

sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'web_and_database'))
from locations.ims_stations import get_ims_station_for_beach

logger = logging.getLogger(__name__)

# Lamps read a wind of exactly 0 as missing data, so a real calm is shown as this.
CALM_WIND_MPS = 0.1


def average_wind(readings):
    """Mean speed, and the direction of the summed wind vectors (so 350 and 10 give 0)."""
    speed = sum(r["wind_speed_mps"] for r in readings) / len(readings)
    x = y = 0.0
    for r in readings:
        angle = math.radians(r.get("wind_direction_deg") or 0)
        x += r["wind_speed_mps"] * math.cos(angle)
        y += r["wind_speed_mps"] * math.sin(angle)
    direction = round(math.degrees(math.atan2(y, x))) % 360
    return {"wind_speed_mps": speed, "wind_direction_deg": direction}


def get_wind(location, forecast_urls):
    """Wind for a location, or None if no source answered."""
    station = get_ims_station_for_beach(location)
    wind = get_measured_wind(station) if station else None

    if not wind:
        # has_fallback: never wait minutes to retry one source; the next cycle does.
        answers = [fetch_surf_data(None, url, has_fallback=True) for url in forecast_urls]
        answers = [a for a in answers if a and a.get("wind_speed_mps") is not None]
        if not answers:
            return None
        logger.info(f"🌬️ {location}: averaging {len(answers)} of {len(forecast_urls)} wind sources")
        wind = average_wind(answers)

    normalize_low_values(wind)
    wind["wind_speed_mps"] = wind["wind_speed_mps"] or CALM_WIND_MPS
    return wind
