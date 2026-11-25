import pytz
from datetime import datetime, timedelta
import logging
from data_base import LOCATION_TIMEZONES

logger = logging.getLogger(__name__)

# In-memory cache for sunset calculations (expires every 24 hours)
_sunset_cache = {}
_sunset_cache_timeout = 86400  # 24 hours in seconds

# In-memory cache for user coordinates (expires every 1 hour)
_coordinates_cache = {}
_coordinates_cache_timeout = 3600  # 1 hour in seconds

def get_sunset_info_cached(location, get_sunset_func, trigger_window_minutes=15):
    """
    Cache sunset calculations per location (only changes once per day).

    Args:
        location: Location string (e.g., "Tel Aviv, Israel")
        get_sunset_func: The actual sunset calculation function from sunset_calculator
        trigger_window_minutes: Minutes before/after sunset to trigger animation

    Returns:
        dict: Cached sunset info {sunset_trigger, day_of_year}
    """
    cache_key = location
    now = datetime.now()

    # Check if cache exists and is still valid
    if cache_key in _sunset_cache:
        cached_time, cached_value = _sunset_cache[cache_key]
        if (now - cached_time).total_seconds() < _sunset_cache_timeout:
            return cached_value

    # Cache miss or expired - calculate and cache
    sunset_info = get_sunset_func(location, trigger_window_minutes=trigger_window_minutes)
    _sunset_cache[cache_key] = (now, sunset_info)

    return sunset_info

def get_coordinates_cached(user_id, user_location, location_coords_dict):
    """
    Cache user coordinates per user_id (only changes when user changes location).

    Args:
        user_id: User ID (for cache key)
        user_location: User's location string
        location_coords_dict: Dictionary of location -> {latitude, longitude}

    Returns:
        dict: {latitude, longitude} for the location
    """
    cache_key = f"user_{user_id}"
    now = datetime.now()

    # Check if cache exists and is still valid
    if cache_key in _coordinates_cache:
        cached_time, cached_value, cached_location = _coordinates_cache[cache_key]
        if (now - cached_time).total_seconds() < _coordinates_cache_timeout:
            # Also check if location hasn't changed (invalidate if it has)
            if cached_location == user_location:
                return cached_value

    # Cache miss, expired, or location changed - fetch and cache
    location_data = location_coords_dict.get(user_location)
    if not location_data:
        location_data = location_coords_dict.get("Tel Aviv", {"latitude": 32.0853, "longitude": 34.7818})

    _coordinates_cache[cache_key] = (now, location_data, user_location)

    return location_data

def invalidate_user_coordinates_cache(user_id):
    """Invalidate coordinates cache for a user (call when user changes location)."""
    cache_key = f"user_{user_id}"
    if cache_key in _coordinates_cache:
        del _coordinates_cache[cache_key]

def get_current_tz_offset(user_location):
    """
    Get current UTC offset in hours for user's location.
    Automatically handles DST transitions.

    Args:
        user_location: User's location string (e.g., "Tel Aviv, Israel")

    Returns:
        int: UTC offset in hours (e.g., 2 for IST winter, 3 for IDT summer)
    """
    if not user_location or user_location not in LOCATION_TIMEZONES:
        logger.warning(f"Location '{user_location}' not in LOCATION_TIMEZONES, defaulting to UTC+2")
        return 2

    try:
        timezone_str = LOCATION_TIMEZONES[user_location]
        local_tz = pytz.timezone(timezone_str)
        now = datetime.now(local_tz)
        offset_seconds = now.utcoffset().total_seconds()
        offset_hours = int(offset_seconds / 3600)
        return offset_hours
    except Exception as e:
        logger.warning(f"Error calculating tz_offset for {user_location}: {e}")
        return 2

def is_quiet_hours(user_location, quiet_times_enabled=True, quiet_start_hour=22, quiet_end_hour=6):
    """
    Check if current time in user's location is within quiet hours (sleep time).

    Args:
        user_location: User's location string (e.g., "Tel Aviv, Israel")
        quiet_times_enabled: bool indicating if quiet hours feature is enabled
        quiet_start_hour: Hour when quiet period starts (22 = 10 PM)
        quiet_end_hour: Hour when quiet period ends (6 = 6 AM)

    Returns:
        bool: True if within quiet hours, False otherwise
    """
    if not quiet_times_enabled:
        return False

    if not user_location or user_location not in LOCATION_TIMEZONES:
        return False  # Default to no quiet hours if location unknown

    try:
        timezone_str = LOCATION_TIMEZONES[user_location]
        local_tz = pytz.timezone(timezone_str)
        current_time = datetime.now(local_tz)
        current_hour = current_time.hour

        # Handle overnight quiet hours (e.g., 22:00 to 06:00)
        if quiet_start_hour > quiet_end_hour:
            return current_hour >= quiet_start_hour or current_hour < quiet_end_hour
        else:
            return quiet_start_hour <= current_hour < quiet_end_hour

    except Exception as e:
        logger.warning(f"Error checking quiet hours for {user_location}: {e}")
        return False  # Default to no quiet hours on error

def is_off_hours(user_location, off_time_start, off_time_end, off_times_enabled):
    """
    Check if current time in user's location is within user-defined off hours.

    Args:
        user_location: User's location string (e.g., "Tel Aviv, Israel")
        off_time_start: datetime.time object for off period start
        off_time_end: datetime.time object for off period end
        off_times_enabled: bool indicating if off-times feature is enabled

    Returns:
        bool: True if within off hours, False otherwise
    """
    if not off_times_enabled or not off_time_start or not off_time_end:
        return False

    if not user_location or user_location not in LOCATION_TIMEZONES:
        return False

    try:
        timezone_str = LOCATION_TIMEZONES[user_location]
        local_tz = pytz.timezone(timezone_str)
        current_time = datetime.now(local_tz).time()

        # Handle overnight off hours (e.g., 22:00 to 06:00)
        if off_time_start > off_time_end:
            return current_time >= off_time_start or current_time < off_time_end
        else:
            return off_time_start <= current_time < off_time_end

    except Exception as e:
        logger.warning(f"Error checking off hours for {user_location}: {e}")
        return False


def get_hours_status_for_user(user):
    """
    Quiet/off hours status for a user, from their location and settings.
    The one place that maps user settings to is_quiet_hours / is_off_hours.

    Returns:
        tuple: (quiet_hours_active, off_hours_active)
    """
    quiet_hours_active = is_quiet_hours(
        user.location,
        getattr(user, 'quiet_times_enabled', True)
    )
    off_hours_active = is_off_hours(
        user.location,
        getattr(user, 'off_time_start', None),
        getattr(user, 'off_time_end', None),
        getattr(user, 'off_times_enabled', False)
    )
    return quiet_hours_active, off_hours_active

def convert_wind_direction(degrees):
    """Convert wind direction from degrees to compass direction"""
    if degrees is None:
        return "--"
    
    directions = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                 "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    index = round(degrees / 22.5) % 16
    return directions[index]
