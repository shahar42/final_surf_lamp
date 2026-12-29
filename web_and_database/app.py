'''
creates the flask app
applies configuration 

author: shahar nitzan
'''


from flask import Flask, render_template, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from config import configure_app
from utils.helpers import convert_wind_direction
from utils.location_refresh import mask_api_keys_in_logs
from flask import redirect, url_for
from blueprints import (
    auth, dashboard, api_user,
    api_arduino, api_locations, reports, admin, landing,
    notifications, api_health, api_beaches
)

def create_app():
    app = Flask(__name__)
    mask_api_keys_in_logs()

    # Configure app
    configure_app(app)

    # Fix for Render's reverse proxy
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # Register filters
    app.jinja_env.filters['wind_direction'] = convert_wind_direction

    # Shared values for every template (see partials/shared_config_script.html)
    from shared_config import LED_THEMES, DEFAULT_LED_THEME, DEFAULT_WIND_THRESHOLD_KNOTS, DEFAULT_WAVE_THRESHOLD_M, MPS_TO_KNOTS, LAMP_FETCH_INTERVAL_MINUTES, LAMP_DISPLAY_SCALE
    from config import THRESHOLD_LIMITS
    app.jinja_env.globals['THRESHOLD_LIMITS'] = THRESHOLD_LIMITS
    app.jinja_env.globals['LED_THEMES'] = LED_THEMES
    app.jinja_env.globals['DEFAULT_LED_THEME'] = DEFAULT_LED_THEME
    app.jinja_env.globals['DEFAULT_WIND_THRESHOLD_KNOTS'] = DEFAULT_WIND_THRESHOLD_KNOTS
    app.jinja_env.globals['DEFAULT_WAVE_THRESHOLD_M'] = DEFAULT_WAVE_THRESHOLD_M
    app.jinja_env.globals['MPS_TO_KNOTS'] = MPS_TO_KNOTS
    app.jinja_env.globals['LAMP_DISPLAY_SCALE'] = LAMP_DISPLAY_SCALE
    app.jinja_env.globals['LAMP_FETCH_INTERVAL_MINUTES'] = LAMP_FETCH_INTERVAL_MINUTES

    # Register blueprints
    app.register_blueprint(landing.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(dashboard.bp)
    app.register_blueprint(api_user.bp)
    app.register_blueprint(api_arduino.bp)
    app.register_blueprint(api_locations.bp)  # Public location conditions (CDN-cacheable)
    app.register_blueprint(reports.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(notifications.bp)
    app.register_blueprint(api_health.bp)
    app.register_blueprint(api_beaches.bp)  # Beach search API

    # Service Worker for PWA
    @app.route('/sw.js')
    def service_worker():
        return send_from_directory(app.static_folder, 'sw.js')

    # Root route redirects to dashboard (which auto-redirects to login if not logged in)
    @app.route('/')
    def index():
        return redirect(url_for('dashboard.dashboard'))

    # Legal pages
    @app.route('/privacy-policy')
    def privacy_policy():
        return render_template('privacy_policy.html')

    @app.route('/privacy-policy-he')
    def privacy_policy_he():
        return render_template('privacy_policy_he.html')

    @app.route('/terms-of-service')
    def terms_of_service():
        return render_template('terms_of_service.html')

    @app.route('/terms-of-service-he')
    def terms_of_service_he():
        return render_template('terms_of_service_he.html')

    @app.route('/warranty')
    def warranty():
        return render_template('warranty.html')

    @app.route('/accessibility-statement')
    def accessibility_statement():
        return render_template('accessibility_statement.html')

    # Developer tools
    @app.route('/arrow-playground')
    def arrow_playground():
        return render_template('arrow_playground.html')

    @app.route('/led-underlayer-playground')
    def led_underlayer_playground():
        return render_template('led_underlayer_playground.html')

    return app

app = create_app()

if __name__ == '__main__':
    import os
    debug_mode = os.getenv('FLASK_DEBUG', 'False').lower() == 'true'
    app.run(host='0.0.0.0', port=5001, debug=debug_mode)