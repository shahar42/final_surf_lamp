'''
defines the users dashboar page
author: shahar nitzan
'''

import os
import logging
import markdown
from datetime import datetime, timezone, timedelta
from flask import Blueprint, render_template, request, flash, redirect, url_for, session, jsonify
from config import SURF_LOCATIONS, BRIGHTNESS_LEVELS, DEFAULT_BRIGHTNESS
from utils.decorators import login_required
from utils.device_id import InvalidDeviceIdentifier, format_device_id, normalize_device_id
from data_base import get_user_lamp_data, add_arduino_to_user
from shared_config import DEFAULT_WAVE_THRESHOLD_M, DEFAULT_WIND_THRESHOLD_KNOTS

logger = logging.getLogger(__name__)

bp = Blueprint('dashboard', __name__)


def _build_dashboard_data(user_email):
    """Build dashboard data from user email.

    Returns:
        tuple: (dashboard_data dict, user object) or (None, None) on error
    """
    user, arduinos, location = get_user_lamp_data(user_email)

    if not user:
        return None, None

    dashboard_data = {
        'user': {
            'username': user.username,
            'email': user.email,
            'location': user.location,
            'theme': user.theme,
            'preferred_output': user.preferred_output,
            'wave_threshold_m': user.wave_threshold_m if user.wave_threshold_m is not None else DEFAULT_WAVE_THRESHOLD_M,
            'wave_threshold_max_m': user.wave_threshold_max_m,
            'wind_threshold_knots': user.wind_threshold_knots or DEFAULT_WIND_THRESHOLD_KNOTS,
            'wind_threshold_max_knots': user.wind_threshold_max_knots,
            'is_admin': getattr(user, 'is_admin', False),
            'brightness_level': getattr(user, 'brightness_level', None) or DEFAULT_BRIGHTNESS,
            'off_times_enabled': getattr(user, 'off_times_enabled', False),
            'off_time_start': getattr(user, 'off_time_start', None),
            'off_time_end': getattr(user, 'off_time_end', None),
            'quiet_times_enabled': getattr(user, 'quiet_times_enabled', True)
        },
        'arduinos': [
            {
                'arduino_id': arduino.arduino_id,
                # What the user actually recognises: the address printed on
                # the lamp's WiFi setup page, the same one they pasted.
                'display_id': format_device_id(arduino.arduino_id),
                'location': arduino.location,
                'last_poll_time': arduino.last_poll_time
            }
            for arduino in arduinos
        ],
        'conditions': None
    }

    if location and location.last_updated:
        # Only show conditions if data is fresh (updated within the last hour)
        from shared_config import LAMP_ONLINE_THRESHOLD_SECONDS
        freshness_cutoff = datetime.now(timezone.utc) - timedelta(seconds=LAMP_ONLINE_THRESHOLD_SECONDS)
        last_updated = location.last_updated
        if last_updated.tzinfo is None:
            last_updated = last_updated.replace(tzinfo=timezone.utc)

        if last_updated >= freshness_cutoff:
            dashboard_data['conditions'] = {
                'wave_height_m': location.wave_height_m or 0.0,
                'wave_period_s': location.wave_period_s or 0.0,
                'wind_speed_mps': location.wind_speed_mps or 0.0,
                'wind_direction_deg': location.wind_direction_deg or 0,
                'last_updated': location.last_updated
            }

    return dashboard_data, user


@bp.route("/add-arduino", methods=['POST'])
@login_required
def add_arduino():
    """Endpoint to link a new Arduino to the user's account"""
    user_id = session.get('user_id')
    data = request.get_json(silent=True) or {}

    # Normal flow: the MAC address pasted from the lamp's WiFi setup page.
    # Legacy: a numeric Arduino ID from a QR card. Either goes through the
    # same resolver the registration form uses.
    identifier = data.get('mac_address') or data.get('arduino_id')
    location = data.get('location')

    if not identifier or not location:
        return jsonify({'success': False, 'message': 'Missing MAC address or Location'}), 400

    try:
        arduino_id = normalize_device_id(identifier)
    except InvalidDeviceIdentifier as e:
        return jsonify({'success': False, 'message': str(e)}), 400

    success, message = add_arduino_to_user(user_id, arduino_id, location)
    
    if success:
        return jsonify({'success': True, 'message': message}), 200
    else:
        return jsonify({'success': False, 'message': message}), 400

def _linked_lamps_feature_enabled():
    """Linked Lamps (multi-lamp linking) section on the dashboard; off until it ships."""
    return os.getenv('LINKED_LAMPS_FEATURE_ENABLED', 'false').lower() == 'true'

@bp.route("/dashboard")
@login_required
def dashboard():
    """
    Displays the user's personalized dashboard.
    """
    user_email = session.get('user_email')
    dashboard_data, user = _build_dashboard_data(user_email)

    if not dashboard_data:
        flash('Error loading your data. Please contact support.', 'error')
        return redirect(url_for('auth.login'))

    off_hours_feature_enabled = os.getenv('OFF_HOURS_FEATURE_ENABLED', 'false').lower() == 'true'

    return render_template('dashboard.html', data=dashboard_data, locations=SURF_LOCATIONS, off_hours_feature_enabled=off_hours_feature_enabled, linked_lamps_feature_enabled=_linked_lamps_feature_enabled(), brightness_levels=BRIGHTNESS_LEVELS)

@bp.route("/dashboard/<view_type>")
@login_required
def dashboard_view(view_type):
    """
    Displays the user's personalized dashboard with a specific view.
    """
    user_email = session.get('user_email')
    dashboard_data, user = _build_dashboard_data(user_email)

    if not dashboard_data:
        flash('Error loading your data. Please contact support.', 'error')
        return redirect(url_for('auth.login'))

    return render_template('dashboard.html', data=dashboard_data, locations=SURF_LOCATIONS, linked_lamps_feature_enabled=_linked_lamps_feature_enabled(), brightness_levels=BRIGHTNESS_LEVELS)

@bp.route("/themes")
@login_required
def themes_page():
    """
    Displays the LED theme configuration page.
    """
    user_email = session.get('user_email')
    user, arduinos, location = get_user_lamp_data(user_email)

    if not user:
        flash('Error loading your data. Please contact support.', 'error')
        return redirect(url_for('auth.login'))

    user_data = {
        'user': {
            'username': user.username,
            'theme': user.theme or 'classic_surf'
        }
    }

    return render_template('themes.html', data=user_data)

@bp.route("/wifi-setup-guide")
@login_required
def wifi_setup_guide():
    """
    Display WiFi setup instructions for configuring lamp WiFi connection.
    """
    try:
        # Read markdown file from parent directory (web_and_database)
        markdown_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Wifi_Config_instructions.md')
        with open(markdown_path, 'r', encoding='utf-8') as f:
            markdown_content = f.read()

        html_content = markdown.markdown(markdown_content, extensions=['extra', 'nl2br'])

        return render_template('wifi_setup_guide.html', instructions_html=html_content)
    except FileNotFoundError:
        flash('WiFi setup guide not found. Please contact support.', 'error')
        return redirect(url_for('dashboard.dashboard'))
    except Exception as e:
        logger.error(f"Error loading WiFi setup guide: {e}")
        flash('Error loading WiFi setup guide.', 'error')
        return redirect(url_for('dashboard.dashboard'))
