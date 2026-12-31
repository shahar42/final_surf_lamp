"""
Israel Meteorological Service (IMS) coastal stations that measure wind, and
which of them (if any) is close enough to speak for a beach.
"""

from math import asin, cos, radians, sin, sqrt
from typing import Optional

from .beach_service import get_beach_coordinates

# A station further away than this does not represent the beach.
MAX_STATION_DISTANCE_KM = 5.0

# Station number in the IMS file -> name and approximate position. Only the
# stations checked in the December 2026 wind comparison are listed.
IMS_STATIONS = {
    "106": {"name": "Rosh HaNiqra", "latitude": 33.081, "longitude": 35.108},
    "44": {"name": "En Karmel", "latitude": 32.681, "longitude": 34.959},
    "46": {"name": "Hadera Port", "latitude": 32.473, "longitude": 34.881},
    "178": {"name": "Tel Aviv Coast", "latitude": 32.058, "longitude": 34.759},
}


def _distance_km(lat1, lng1, lat2, lng2) -> float:
    lat1, lng1, lat2, lng2 = map(radians, (lat1, lng1, lat2, lng2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(a))


def get_ims_station_for_beach(beach_name: str) -> Optional[str]:
    """Number of the nearest IMS station within range of the beach, or None."""
    coords = get_beach_coordinates(beach_name)
    if not coords:
        return None
    distance, number = min(
        (_distance_km(*coords, s["latitude"], s["longitude"]), number)
        for number, s in IMS_STATIONS.items()
    )
    return number if distance <= MAX_STATION_DISTANCE_KM else None
