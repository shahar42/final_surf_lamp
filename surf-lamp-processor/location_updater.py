"""
Fetch current conditions for one location and save them.

Used by the background processor for every active location, and by the web
app for a single location when a lamp is registered there.
"""

import logging
import os
import sys

from lamp_repository import get_current_location_values, update_location_conditions
from weather_api_client import fetch_surf_data_with_fallback

sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
from shared_config import get_api_sources_for_location, get_wave_calculation_method

logger = logging.getLogger(__name__)


def is_data_identical(old_data, new_data):
    """Check if surf data is essentially identical"""
    if not old_data:
        return False
        
    fields = ['wave_height_m', 'wave_period_s', 'wind_speed_mps', 'wind_direction_deg']
    for field in fields:
        old_val = old_data.get(field)
        new_val = new_data.get(field)
        
        # If both are None, they match
        if old_val is None and new_val is None:
            continue
        # If one is None, they don't match
        if old_val is None or new_val is None:
            return False
            
        # Float comparison with small tolerance
        try:
            if abs(float(old_val) - float(new_val)) > 0.001:
                return False
        except (ValueError, TypeError):
            return False
            
    return True


def update_location(engine, location):
    """Fetch wave and wind data for a location and store it.

    Returns:
        bool: True if the location was updated
    """
    # Get API sources with priority fallback from shared config
    api_sources = get_api_sources_for_location(location)
    wave_calculation_method = get_wave_calculation_method(location)

    use_wind_calculation = wave_calculation_method == 'formula'

    wave_data = fetch_surf_data_with_fallback(
        None,
        api_sources['wave'],
        wave_calculation_method
    )
    wind_data = fetch_surf_data_with_fallback(
        None,
        api_sources['wind'],
        wave_calculation_method
    )
    if not wind_data:
        logger.error(f"❌ No wind data obtained for location {location} (all wind endpoints failed)")

    # Combine data - for non-formula locations, wind-based wave calculation is NOT a fallback
    combined_surf_data = {}
    if wave_data:
        combined_surf_data.update(wave_data)
    if wind_data:
        # Only use wind data if it contains actual wind values or if location uses formula method
        if use_wind_calculation:
            combined_surf_data.update(wind_data)
        else:
            # For API-based locations, only keep wind values, never wind-calculated waves
            combined_surf_data['wind_speed_mps'] = wind_data.get('wind_speed_mps')
            combined_surf_data['wind_direction_deg'] = wind_data.get('wind_direction_deg')

    if not combined_surf_data or not wave_data:
        logger.error(f"❌ No wave data obtained for location {location} (all wave endpoints failed)")
        return False

    # Check for staleness - get current values from database
    old_data = get_current_location_values(engine, location)
    current_consecutive = old_data.get('consecutive_identical_updates', 0) if old_data else 0

    is_identical = is_data_identical(old_data, combined_surf_data)

    new_consecutive = current_consecutive + 1 if is_identical else 0
    should_update_timestamp = not is_identical

    if is_identical:
         logger.warning(f"⚠️  Data is identical to previous fetch (Count: {new_consecutive})")

    # Update location table
    return update_location_conditions(
        engine, 
        location, 
        combined_surf_data, 
        consecutive_identical_updates=new_consecutive, 
        update_timestamp=should_update_timestamp
    )
